import os
import re
import ast
import json
import sys
import yaml
import pathlib
# import google.generativeai as genai
from google import genai
from typing import Dict, List, Any, Optional
from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

# Repo root is four levels up from this file:
# tools -> planner_agent -> agents -> cloud_orchestrator -> cloud-orchestrator
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))
from cloud_orchestrator.load_env import load_repo_env

load_repo_env()
client = genai.Client()

# Load capabilities catalog
_CAP_FILE = pathlib.Path(__file__).parents[2] / "capabilities.yaml"
CAPS = yaml.safe_load(open(_CAP_FILE))

# Utility to call LLM
def call_llm(prompt: str, model: str = "gemini-3.5-flash-lite") -> str:
    response = client.models.generate_content(
        model=model,
        contents=prompt,
    )
    return response.text.strip()


from typing import Dict, Any
import ast
import re

# ✅ Shared state variable
tool_calls: List[Dict[str, Any]] = []

# Actions the Worker Hub can actually create. Everything else is dropped from plans.
_IMPLEMENTED_ACTIONS = {
    "storage.create_bucket",
    "storage.upload_blob",
    "pubsub.create_topic",
    "pubsub.create_subscription",
    "iam.create_sa",
    "iam.grant_role",
    "bigquery.create_dataset",
    "bigquery.create_table",
    "firestore.create_db",
    "secretmanager.create_secret",
    "secretmanager.add_version",
    "cloudmonitoring.create_dashboard",
    "cloudmonitoring.create_alert",
    "compute.create_vm",
    "dataflow.launch_flex_template",
    "cloudsql.create_instance",
    "gke.create_cluster",
    "gke.helm_install",
    "vertex.train_custom",
    "vertex.deploy_endpoint",
    "artifactregistry.create_repo",
    "cloudbuild.build_docker",
}


def _strip_field_label(value: str) -> str:
    """Drop accidental labels the model copies into values, e.g. 'Secret: x'."""
    text = (value or "").strip()
    for prefix in (
        "secret value:",
        "secret:",
        "password:",
        "prefix:",
        "name prefix:",
        "region:",
        "project id:",
        "project:",
    ):
        if text.lower().startswith(prefix):
            return text[len(prefix) :].strip()
    return text


def _canonicalize_params(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Force planner params onto the worker's expected keys."""
    p = dict(params or {})
    if action == "pubsub.create_topic":
        p["topic_id"] = (
            p.get("topic_id") or p.get("topic_name") or p.get("topic") or p.get("name") or ""
        )
        p.pop("topic_name", None)
    elif action == "pubsub.create_subscription":
        p["topic_id"] = p.get("topic_id") or p.get("topic_name") or p.get("topic") or ""
        p["subscription_id"] = (
            p.get("subscription_id")
            or p.get("subscription_name")
            or p.get("subscription")
            or p.get("name")
            or ""
        )
    elif action == "firestore.create_db":
        p["database_id"] = (
            p.get("database_id") or p.get("db_name") or p.get("database") or p.get("name") or ""
        )
        if p.get("location") and not p.get("location_id"):
            p["location_id"] = p["location"]
    elif action == "secretmanager.create_secret":
        p["secret_id"] = (
            p.get("secret_id") or p.get("secret_name") or p.get("name") or ""
        )
        raw = p.get("data") or p.get("payload") or p.get("value") or ""
        p["data"] = _strip_field_label(str(raw)) if raw else ""
    elif action == "iam.create_sa":
        p["account_id"] = (
            p.get("account_id") or p.get("service_account_id") or p.get("sa_id") or ""
        )
        if not p.get("display_name"):
            p["display_name"] = p.get("account_id") or p.get("name") or "App Service Account"
    elif action == "cloudmonitoring.create_dashboard":
        p["dashboard_display_name"] = (
            p.get("dashboard_display_name")
            or p.get("display_name")
            or p.get("dashboard_name")
            or p.get("dashboard_id")
            or p.get("name")
            or "Status Dashboard"
        )
    elif action == "storage.create_bucket":
        p["bucket_name"] = p.get("bucket_name") or p.get("bucket") or p.get("name") or ""
        p["location"] = p.get("location") or p.get("region") or "us-central1"
    return p


def _goal_gaps(user_text: str, calls: List[Dict[str, Any]]) -> List[str]:
    """Return human-readable gaps if the plan under-covers a full app setup."""
    text = (user_text or "").lower()
    actions = {(c or {}).get("action") for c in calls or []}
    gaps: List[str] = []
    wants_setup = any(
        w in text
        for w in ("set up", "setup", "create", "provision", "build", "set the rest")
    )
    if not wants_setup:
        return gaps
    if any(w in text for w in ("photo", "upload", "file", "image", "bucket")):
        if "storage.create_bucket" not in actions:
            gaps.append("storage bucket for photos/files")
    if any(w in text for w in ("message", "mailbox", "notify", "pubsub", "topic")):
        if "pubsub.create_topic" not in actions:
            gaps.append("pubsub topic for messages")
    if any(w in text for w in ("live list", "missing", "firestore", "database", "records")):
        if "firestore.create_db" not in actions:
            gaps.append("firestore database for the live list")
    if any(w in text for w in ("archive", "old finds", "history")):
        # archive can be a second bucket — only flag if zero buckets
        buckets = [
            c for c in calls or [] if (c or {}).get("action") == "storage.create_bucket"
        ]
        if len(buckets) < 2 and "archive" in text:
            gaps.append("second storage bucket (or dataset) for archives")
    if any(w in text for w in ("account", "service account", "its own account")):
        if "iam.create_sa" not in actions:
            gaps.append("service account for the app")
    if any(w in text for w in ("password", "secret", "hidden")):
        if "secretmanager.create_secret" not in actions:
            gaps.append("secret manager secret for the password")
    if any(w in text for w in ("status", "working", "dashboard", "monitor", "page so")):
        if "cloudmonitoring.create_dashboard" not in actions:
            gaps.append("monitoring dashboard status page")
    return gaps


def _merge_user_context(prompt: str, tool_context: Optional[ToolContext]) -> str:
    """Keep the original ask + later answers as plain conversation for Gemini."""
    latest = (prompt or "").strip()
    if tool_context is None:
        return latest

    original = (tool_context.state.get("original_user_request") or "").strip()
    prior_answers = list(tool_context.state.get("user_answers") or [])
    env_project = os.getenv("GOOGLE_CLOUD_PROJECT") or ""

    if not original:
        tool_context.state["original_user_request"] = latest
        tool_context.state["user_answers"] = []
        if env_project:
            return (
                f"{latest}\n\n(Default Google Cloud project from environment: "
                f"{env_project} — use this unless the user named a different one.)"
            )
        return latest

    answer = latest
    if original and original in latest and latest != original:
        idx = latest.find(original)
        tail = latest[idx + len(original) :].strip(" \n,.-")
        if tail:
            answer = tail
    if answer and answer != original and answer not in prior_answers:
        if not answer.startswith(original[:80]):
            prior_answers.append(answer)
            tool_context.state["user_answers"] = prior_answers

    parts = [f"Original request:\n{original}"]
    if prior_answers:
        parts.append(
            "User answers so far (treat these as already known — do not re-ask):\n"
            + "\n".join(f"- {a}" for a in prior_answers)
        )
    if env_project:
        parts.append(
            f"Default Google Cloud project from environment: {env_project} "
            "(use this unless the user named a different one)."
        )
    parts.append(
        "Read the conversation naturally. Use every detail already given. "
        "Only ask for what is still genuinely missing."
    )
    return "\n\n".join(parts)


def _parse_plan_or_questions(raw: str) -> Any:
    """Parse a model reply into a plan/clarification dict or a tool-call list."""
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json|python)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text).strip()
    text = re.sub(r"^(output|response)\s*:\s*", "", text, flags=re.IGNORECASE).strip()

    # Prefer dict when the model returned clarification or {create_resources, tool_calls}.
    if "needs_clarification" in text or "tool_calls" in text:
        matchers = (r"(\{.*\})", r"(\[.*\])")
    else:
        matchers = (r"(\[.*\])", r"(\{.*\})")

    for matcher in matchers:
        m = re.search(matcher, text, flags=re.DOTALL)
        if not m:
            continue
        blob = m.group(1)
        for loader in (ast.literal_eval, json.loads):
            try:
                return loader(blob)
            except Exception:
                continue
    for loader in (ast.literal_eval, json.loads):
        try:
            return loader(text)
        except Exception:
            continue
    raise ValueError(f"Could not parse planner reply: {text[:400]}")


@FunctionTool
def build_tool_plan(prompt: str, tool_context: Optional[ToolContext] = None) -> Dict[str, Any]:
    """
    Use Gemini NLP to turn a free-form user request into either clarifying
    questions or an ordered list of GCP tool calls.
    Saves the list on the session so the guard and worker hub can read it.
    """

    env_project = os.getenv("GOOGLE_CLOUD_PROJECT") or ""
    SYSTEM = f"""
You are a GCP orchestration planner. Understand the user in natural language.
Map everyday goals (photos, messages, live lists, passwords, status pages)
onto Google Cloud resources yourself. Do not invent rigid keyword rules —
read the conversation and decide.

If anything important is still missing, respond ONLY with a Python dict:
{{"needs_clarification": True, "questions": ["question 1", "question 2"], "create_resources": null}}

Ask every missing question in that one list. Do not re-ask anything already
answered in the USER message. Do not ask confirmatory yes/no for values they
already gave.

Typical gaps (ask only when absent):
- Google Cloud project id — if env default is "{env_project or "none"}" and
  they did not name another project, USE that default and do not ask
- Region for regional resources
- Names or a short shared name prefix
- Secret/password value when Secret Manager is needed
- Create now vs plan/diagram only — if they clearly asked you to set things
  up / create / provision, set create_resources true and do not ask again;
  if they clearly want plan/diagram only, set create_resources false
- Explicit yes before any VM, GKE cluster, or Cloud SQL instance

If you have enough detail, respond ONLY with a Python dict:
{{
  "create_resources": true or false,
  "tool_calls": [ {{"action": "...", "params": {{...}}}}, ... ]
}}
No markdown fences. No commentary. Only the clarification dict or the plan dict.

Use ONLY these actions (never plan Cloud Run, Cloud Functions, VPC, Dataproc,
or Cloud Deploy):
- storage.create_bucket, storage.upload_blob
- pubsub.create_topic, pubsub.create_subscription
- iam.create_sa, iam.grant_role
- bigquery.create_dataset, bigquery.create_table
- firestore.create_db
- secretmanager.create_secret, secretmanager.add_version
- cloudmonitoring.create_dashboard, cloudmonitoring.create_alert
- compute.create_vm (only with explicit user yes)
- dataflow.launch_flex_template
- cloudsql.create_instance (only with explicit user yes)
- gke.create_cluster, gke.helm_install (only with explicit user yes)
- vertex.train_custom, vertex.deploy_endpoint
- artifactregistry.create_repo
- cloudbuild.build_docker

For a status page without servers/clusters, use cloudmonitoring.create_dashboard.
Never plan Cloud Run unless the user explicitly asked for a web service/server.

Exact param keys (do not invent aliases):
- storage.create_bucket: project_id, bucket_name, location
- pubsub.create_topic: project_id, topic_id
- pubsub.create_subscription: project_id, topic_id, subscription_id
- firestore.create_db: project_id, database_id, location
- iam.create_sa: project_id, account_id, display_name
- secretmanager.create_secret: project_id, secret_id, data
- cloudmonitoring.create_dashboard: project_id, dashboard_display_name, region

Rules for tool_calls:
1. Order matters — dependencies first
2. Use values the user provided; do not invent passwords or project ids
3. When they ask to set up a full app, cover EVERY goal:
   photos → storage bucket(s); messages → pubsub topic (+ subscription if useful);
   live list → firestore; archive → second bucket; app account → iam.create_sa;
   hidden password → secretmanager.create_secret; status page → cloudmonitoring.create_dashboard
4. Usually 5–10 essential actions; do not underspecify a full setup
5. Set project_id on every tool call
6. secretmanager data must be ONLY the raw password (never "Secret:" labels)
7. If they said no servers/clusters/sql, omit compute, gke, cloudsql, and Cloud Run

Full-setup example (prefix dorm-lost-and-found, region us-central1, password gcp123#, create now):
{{
  "create_resources": true,
  "tool_calls": [
    {{"action": "storage.create_bucket", "params": {{"project_id": "cloud-hack-462606", "bucket_name": "dorm-lost-and-found-photos", "location": "us-central1"}}}},
    {{"action": "storage.create_bucket", "params": {{"project_id": "cloud-hack-462606", "bucket_name": "dorm-lost-and-found-archive", "location": "us-central1"}}}},
    {{"action": "pubsub.create_topic", "params": {{"project_id": "cloud-hack-462606", "topic_id": "dorm-lost-and-found-messages"}}}},
    {{"action": "firestore.create_db", "params": {{"project_id": "cloud-hack-462606", "database_id": "dorm-lost-and-found-db", "location": "us-central1"}}}},
    {{"action": "iam.create_sa", "params": {{"project_id": "cloud-hack-462606", "account_id": "dorm-lost-and-found-sa", "display_name": "Dorm Lost and Found SA"}}}},
    {{"action": "secretmanager.create_secret", "params": {{"project_id": "cloud-hack-462606", "secret_id": "dorm-lost-and-found-secret", "data": "gcp123#"}}}},
    {{"action": "cloudmonitoring.create_dashboard", "params": {{"project_id": "cloud-hack-462606", "dashboard_display_name": "dorm-lost-and-found-status", "region": "us-central1"}}}}
  ]
}}
"""
    project_for_plan = env_project or "your-gcp-project-id"
    combined = _merge_user_context(prompt, tool_context)
    # Respect create_resources already set by the Orchestrator when present.
    preset_create = None
    if tool_context is not None and "create_resources" in tool_context.state:
        preset_create = tool_context.state.get("create_resources")

    print("🚀🛠️ BUILD TOOL PLAN")
    print("📎 Combined user context:\n", combined[:500])

    def _ask_model(user_block: str, repair_note: str = "") -> str:
        extra = f"\n\nREPAIR:\n{repair_note}" if repair_note else ""
        model_prompt = f"{SYSTEM}\nUSER:\n{user_block}{extra}"
        print("📨 Prompt to model (head):\n", model_prompt[:300], "...")
        return client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=model_prompt,
        ).text

    def _finalize_list(
        parsed_calls: list, raw: str, create_resources: bool
    ) -> Dict[str, Any]:
        print("📋 Finalizing tool_calls list.")
        print("🚀🛠️ TOOL CALLS", parsed_calls)
        kept: List[Dict[str, Any]] = []
        skipped: List[str] = []
        project_id = project_for_plan
        for call in parsed_calls:
            if not isinstance(call, dict):
                return {
                    "error": "Tool list must be a list of dicts, not strings.",
                    "raw": raw,
                }
            action = call.get("action") or ""
            if action not in _IMPLEMENTED_ACTIONS:
                skipped.append(action or "<missing action>")
                continue
            params = _canonicalize_params(
                action,
                dict(call.get("params"))
                if isinstance(call.get("params"), dict)
                else {},
            )
            pid = params.get("project_id")
            if pid:
                project_id = pid
            if not params.get("project_id") and project_for_plan:
                params["project_id"] = project_for_plan
            call = dict(call)
            call["params"] = params
            kept.append(call)

        if not kept:
            return {
                "error": "No implemented actions in the plan.",
                "skipped": skipped,
                "raw": raw,
            }

        if tool_context is not None:
            tool_context.state["needs_clarification"] = False
            tool_context.state["clarification_questions"] = []
            tool_context.state["planned_tool_calls"] = kept
            tool_context.state["planned_project_id"] = project_id
            tool_context.state["create_resources"] = bool(create_resources)
            tool_context.state["skipped_actions"] = skipped
        print("✅ DONE BUILD TOOL ", kept, "skipped", skipped)
        return {
            "tool_calls": kept,
            "skipped_actions": skipped,
            "create_resources": bool(create_resources),
        }

    def _handle_parsed(parsed: Any, raw: str) -> Dict[str, Any]:
        # Clarification dict
        if isinstance(parsed, dict) and parsed.get("needs_clarification"):
            questions = list(parsed.get("questions") or [])
            if tool_context is not None:
                tool_context.state["needs_clarification"] = True
                tool_context.state["clarification_questions"] = questions
                tool_context.state["planned_tool_calls"] = []
            return {
                "needs_clarification": True,
                "questions": questions,
                "message": (
                    "Need more information before planning. "
                    "Please answer ALL of these in one reply."
                ),
            }

        # Plan as {"create_resources": ..., "tool_calls": [...]}
        if isinstance(parsed, dict) and isinstance(parsed.get("tool_calls"), list):
            create_flag = parsed.get("create_resources")
            if preset_create is not None:
                create_flag = preset_create
            if create_flag is None:
                create_flag = True
            return _finalize_list(parsed["tool_calls"], raw, bool(create_flag))

        # Legacy bare list of tool calls
        if isinstance(parsed, list):
            create_flag = True if preset_create is None else bool(preset_create)
            return _finalize_list(parsed, raw, create_flag)

        return {
            "error": f"Expected plan or clarification dict, got {type(parsed).__name__}",
            "raw": raw,
        }

    try:
        raw = _ask_model(combined)
        print("🧠 Raw model response:\n", raw)
        parsed = _parse_plan_or_questions(raw)
        print("✅ Parsed response:", parsed)
        result = _handle_parsed(parsed, raw)

        # If the plan under-covers the user's goals, force one repair pass.
        if isinstance(result, dict) and result.get("tool_calls"):
            gaps = _goal_gaps(combined, result["tool_calls"])
            if gaps:
                print("🩹 Plan gaps, repairing:", gaps)
                repair = (
                    "Your previous plan was incomplete. It still needs: "
                    + "; ".join(gaps)
                    + ". Return a COMPLETE create_resources + tool_calls dict "
                    "that covers every goal. Use the exact param keys from the "
                    "system instructions. Previous plan was:\n"
                    + str(result["tool_calls"])
                )
                raw2 = _ask_model(combined, repair_note=repair)
                print("🧠 Repair response:\n", raw2)
                parsed2 = _parse_plan_or_questions(raw2)
                repaired = _handle_parsed(parsed2, raw2)
                if isinstance(repaired, dict) and repaired.get("tool_calls"):
                    return repaired
        return result
    except Exception as e:
        print("❌ Exception while parsing tool_calls:", str(e))
        return {
            "error": f"Could not parse tool list: {e}\nRaw: {raw if 'raw' in locals() else ''}"
        }


#FINAL TOOL 
import datetime
import io
import uuid
from typing import List, Dict, Any

import networkx as nx
import matplotlib.pyplot as plt
from google.cloud import storage
import subprocess

import subprocess

import subprocess

def ensure_gcs_bucket(bucket_name: str, project_id: str, location: str) -> bool:
    """Enable GCS API and ensure the bucket exists using gcloud CLI."""

    try:
        print("🔄 Enabling Cloud Storage API...")
        subprocess.run(
            f"gcloud services enable storage.googleapis.com --project {project_id}",
            check=True, shell=True
        )
        print("✅ Cloud Storage API enabled.")
    except subprocess.CalledProcessError as e:
        print("❌ Failed to enable Cloud Storage API:", e)
        return False

    print(f"🔍 Checking if bucket '{bucket_name}' exists...")
    check_cmd = (
        f'gcloud storage buckets list --filter="name={bucket_name}" '
        f'--project={project_id} --format="value(name)"'
    )

    result = subprocess.run(
        check_cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )

    if result.stdout.strip() == bucket_name:
        print("✅ Bucket already exists.")
        return True

    print("📦 Bucket not found. Creating it...")
    try:
        subprocess.run(
            f"gcloud storage buckets create gs://{bucket_name} --location={location} --project={project_id}",
            check=True, shell=True
        )
        print(f"✅ Bucket '{bucket_name}' created.")
        return True
    except subprocess.CalledProcessError as e:
        print("❌ Failed to create bucket:", e)
        return False



def visualize_tool_plan(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Visualizes a tool plan as a DAG, uploads it to Google Cloud Storage,
    and returns a signed image URL with a resized HTML preview.
    """
    if not tool_calls:
        return {
            "message": "⚠️ No tool calls to visualize.",
            "image_markdown": ""
        }

    print("✅ Step 1: Building DAG...")

    dag = nx.DiGraph()
    for idx, call in enumerate(tool_calls):
        action_name = call['action'].split('.')[-1]
        label = f"{idx + 1}. {action_name}"
        dag.add_node(idx, label=label)

    for i in range(len(tool_calls) - 1):
        dag.add_edge(i, i + 1)

    print("✅ Step 2: Drawing the graph...")

    fig, ax = plt.subplots(figsize=(12, 8))
    pos = nx.spring_layout(dag, seed=42, k=0.8, iterations=50)
    labels = nx.get_node_attributes(dag, 'label')
    nx.draw(
        dag,
        pos,
        labels=labels,
        with_labels=True,
        arrows=True,
        node_color='lightblue',
        node_size=4000,
        font_size=9,
        font_color='black',
        node_shape='o',
        alpha=0.9,
        width=1.5,
        edge_color='gray',
        ax=ax
    )
    plt.title("Tool Call DAG")
    plt.tight_layout()

    print("✅ Step 3: Saving graph to buffer...")

    buffer = io.BytesIO()
    plt.savefig(buffer, format='png')
    plt.close(fig)
    buffer.seek(0)

    print("✅ Step 4: Preparing to upload...")

    # --- GCS Config from environment ---
    project_id = os.getenv("GOOGLE_CLOUD_PROJECT")
    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    # Gemini runs in the "global" Vertex location. Cloud Storage buckets need a real region.
    if location == "global":
        location = "us-central1"
    if not project_id:
        return {
            "message": "GOOGLE_CLOUD_PROJECT is not set. Add it to the .env file in the cloud-orchestrator repo root.",
            "image_markdown": "",
        }
    bucket_name = os.getenv("DAG_BUCKET") or f"{project_id}-dag-images"

    if not ensure_gcs_bucket(bucket_name, project_id, location):
        return {
            "message": "❌ Failed to prepare GCS bucket.",
            "image_markdown": ""
        }

    print("✅ Step 5: Uploading image to GCS...")

    filename = f"dag_visualization_{uuid.uuid4()}.png"

    try:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(filename)
        blob.upload_from_file(buffer, content_type='image/png')

        print("✅ Step 6: Generating signed URL...")

        expiration_time = datetime.datetime.utcnow() + datetime.timedelta(minutes=15)
        image_url = blob.generate_signed_url(
            expiration=expiration_time,
            method="GET",
            version="v4",
            response_type="image/png"
        )

        print(f"✅ Image URL generated: {image_url}")

    except Exception as e:
        print(f"❌ Error uploading DAG image: {e}")
        return {
            "message": f"❌ Error uploading DAG image: {e}",
            "image_markdown": ""
        }

    # Final Output
    image_md = (
        "🖼 **Tool Call DAG**<br><br>"
        f'<img src="{image_url}" alt="Tool Call DAG" width="600" /><br>'
        f'<a href="{image_url}" target="_blank">🔗 View full screen</a>'
    )

    return {
        "message": "🧭 Here's your tool plan as a DAG image:",
        "image_markdown": image_md,
        "image_url": image_url
    }



# import random
# from typing import List, Dict, Any

# @FunctionTool
# def visualize_tool_plan(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:
#     """
#     Creates a visual summary of GCP tool calls using:
#     1. High-level emoji flow diagram
#     2. Human-readable breakdown per step with parameters
#     """
#     print("🚀🛠️ VISUALIZE TOOL")
#     if not tool_calls:
#         return {"status": "empty", "message": "⚠️ No tool calls to visualize."}

#     # 🌀 Emoji pool for random assignment
#     emoji_pool = ['🧠', '🚀', '📊', '🌊', '🛠️', '📣', '📥', '🔐', '🪣', '🗄️', '🔧', '📘', '⚡', '🧮', '🎯', '🛡️', '☸️', '🎫', '📦', '📈', '🔎', '📤', '🌐']
#     random.shuffle(emoji_pool)

#     # 🎲 Assign one emoji per tool call (wrap around if too few emojis)
#     emoji_map = {}
#     for i, tool in enumerate(tool_calls):
#         action = tool.get("action", f"step_{i}")
#         emoji_map[action] = emoji_pool[i % len(emoji_pool)]

#     # --- Part 1: High-level flow ---
#     flow_lines = ["🔄 **Execution Flow:**"]
#     flow_chain = []
#     for tool in tool_calls:
#         action = tool.get("action", "unknown")
#         emoji = emoji_map.get(action, "🧩")
#         flow_chain.append(f"{emoji} `{action}`")
#     flow_lines.append(" → ".join(flow_chain))

#     # --- Part 2: Detailed breakdown ---
#     detail_lines = ["\n📋 **Detailed Plan:**"]
#     for idx, tool in enumerate(tool_calls, start=1):
#         action = tool.get("action", "unknown")
#         params = tool.get("params", {})
#         emoji = emoji_map.get(action, "🧩")
#         service, op = action.split(".")
#         header = f"{emoji} **Step {idx}: `{service}.{op}`**"

#         # Render parameters
#         param_lines = []
#         for key, value in params.items():
#             pretty_value = (
#                 f"`{value}`" if isinstance(value, (str, int, float))
#                 else f"```json\n{value}\n```" if isinstance(value, dict)
#                 else str(value)
#             )
#             param_lines.append(f"   • `{key}`: {pretty_value}")

#         step_block = f"{header}\n" + "\n".join(param_lines)
#         detail_lines.append(step_block)

#     final_message = "\n".join([
#         "\n".join(flow_lines),
#         "\n".join(detail_lines)
#     ])

#     return {
#         "status": "success",
#         "message": final_message
#     }




# import datetime
# import io
# import uuid
# from typing import List, Dict, Any

# import networkx as nx
# import matplotlib.pyplot as plt
# from google.cloud import storage


# def visualize_tool_plan(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:
#     """
#     Visualizes a tool plan as a DAG, uploads it to Google Cloud Storage,
#     and returns a card with an embedded image and a clickable URL.
#     """

#     if not tool_calls:
#         return {
#             "card": {
#                 "sections": [
#                     {
#                         "widgets": [
#                             {
#                                 "textParagraph": {
#                                     "text": "⚠️ No tool calls to visualize."
#                                 }
#                             }
#                         ]
#                     }
#                 ]
#             }
#         }

#     # --- 1. Build DAG ---
#     dag = nx.DiGraph()
#     for idx, call in enumerate(tool_calls):
#         action_name = call['action'].split('.')[-1]
#         label = f"{idx + 1}. {action_name}"
#         dag.add_node(idx, label=label)

#     for i in range(len(tool_calls) - 1):
#         dag.add_edge(i, i + 1)

#     # --- 2. Draw the graph ---
#     fig, ax = plt.subplots(figsize=(12, 8))
#     pos = nx.spring_layout(dag, seed=42, k=0.8, iterations=50)
#     labels = nx.get_node_attributes(dag, 'label')
#     nx.draw(
#         dag,
#         pos,
#         labels=labels,
#         with_labels=True,
#         arrows=True,
#         node_color='lightblue',
#         node_size=4000,
#         font_size=9,
#         font_color='black',
#         node_shape='o',
#         alpha=0.9,
#         width=1.5,
#         edge_color='gray',
#         ax=ax
#     )
#     plt.title("Tool Call DAG")
#     plt.tight_layout()

#     # --- 3. Save to buffer ---
#     buffer = io.BytesIO()
#     plt.savefig(buffer, format='png')
#     plt.close(fig)
#     buffer.seek(0)

#     # --- 4. Upload to GCS and generate signed URL ---
#     GCS_BUCKET_NAME = "bucket-trialxxx"  # change this to your actual bucket name
#     filename = f"dag_visualization_{uuid.uuid4()}.png"

#     try:
#         storage_client = storage.Client()
#         bucket = storage_client.bucket(GCS_BUCKET_NAME)
#         blob = bucket.blob(filename)
#         blob.upload_from_file(buffer, content_type='image/png')

#         expiration_time = datetime.datetime.utcnow() + datetime.timedelta(minutes=15)
#         image_url = blob.generate_signed_url(
#             expiration=expiration_time,
#             method="GET",
#             version="v4",
#             response_type="image/png"
#         )

#         print(f"✅ DAG image uploaded and signed URL generated.")

#     except Exception as e:
#         print(f"Error generating or uploading DAG image: {e}")
#         return {
#             "card": {
#                 "sections": [
#                     {
#                         "widgets": [
#                             {
#                                 "textParagraph": {
#                                     "text": f"❌ Error generating or uploading DAG image: {e}"
#                                 }
#                             }
#                         ]
#                     }
#                 ]
#             }
#         }

#     # --- 5. Return the card with image and clickable link ---
#     return {
#         "card": {
#             "sections": [
#                 {
#                     "widgets": [
#                         {
#                             "image": {
#                                 "imageUrl": image_url,
#                                 "altText": "Tool Call DAG Visualization"
#                             }
#                         },
#                         {
#                             "textParagraph": {
#                                 "text": "🧭 Here's your tool plan as a DAG image:"
#                             }
#                         },
#                         {
#                             "buttons": [
#                                 {
#                                     "textButton": {
#                                         "text": "🔗 View DAG",
#                                         "onClick": {
#                                             "openLink": {
#                                                 "url": image_url
#                                             }
#                                         }
#                                     }
#                                 }
#                             ]
#                         }
#                     ]
#                 }
#             ]
#         }
#     }


# import datetime
# import io
# import uuid
# from typing import List, Dict, Any

# import networkx as nx
# import matplotlib.pyplot as plt
# from google.cloud import storage


# def visualize_tool_plan(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:

#     if not tool_calls:
#         print("⚠️ No tool calls to visualize.")
#         return {
#             "error": "No tool calls to visualize."
#         }

#     # Step 1: Create DAG
#     dag = nx.DiGraph()
#     for idx, call in enumerate(tool_calls):
#         label = f"{idx + 1}. {call['action'].split('.')[-1]}"
#         dag.add_node(idx, label=label)
#     for i in range(len(tool_calls) - 1):
#         dag.add_edge(i, i + 1)
#     print("✅ Step 1: DAG created.")

#     # Step 2: Draw DAG
#     fig, ax = plt.subplots(figsize=(12, 8))
#     pos = nx.spring_layout(dag, seed=42, k=0.8)
#     labels = nx.get_node_attributes(dag, 'label')
#     nx.draw(dag, pos, labels=labels, with_labels=True,
#             node_color='lightblue', node_size=4000,
#             font_size=9, font_color='black', edge_color='gray', ax=ax)
#     plt.title("Tool Call DAG")
#     plt.tight_layout()
#     print("✅ Step 2: DAG drawn.")

#     # Step 3: Save to buffer
#     buffer = io.BytesIO()
#     plt.savefig(buffer, format='png')
#     plt.close(fig)
#     buffer.seek(0)
#     print("✅ Step 3: DAG saved to buffer.")

#     # Step 4: Upload to GCS
#     bucket_name = "bucket-trialxxx"
#     filename = f"dag_visualization_{uuid.uuid4()}.png"
#     try:
#         client = storage.Client()
#         bucket = client.bucket(bucket_name)
#         blob = bucket.blob(filename)
#         blob.upload_from_file(buffer, content_type='image/png')
#         url = blob.generate_signed_url(
#             expiration=datetime.timedelta(minutes=15),
#             method="GET",
#             version="v4"
#         )
#         print("✅ Step 4: DAG uploaded and signed URL generated.")
#         return {
#             "image_url": url,
#             "link_text": "🔗 View DAG"
#         }
#     except Exception as e:
#         print(f"❌ Error: {e}")
#         return {
#             "error": str(e)
#         }










