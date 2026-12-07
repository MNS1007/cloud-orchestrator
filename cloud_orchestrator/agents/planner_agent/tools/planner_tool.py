import os
import re
import ast
import json
import sys
import yaml
import pathlib
# import google.generativeai as genai
from google import genai
from typing import Dict, List, Any
from google.adk.tools import FunctionTool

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

@FunctionTool
def build_tool_plan(prompt: str) -> Dict[str, Any]:
    """
    Direct approach: Convert user prompt to ordered list of tool calls.
    Input: free-form user request
    Output: {"tool_calls": [{"action": "...", "params": {...}}, ...]}
    """

    # Step 1: Define system instruction prompt to guide the model's behavior
    SYSTEM = """
You are a GCP orchestration planner. Convert user requests into ordered tool calls.
Respond ONLY with a Python list of tool-call dictionaries in execution order.

Available GCP services and their primary actions:
- Compute Engine: compute.create_vm, compute.delete_vm
- BigQuery: bigquery.create_dataset, bigquery.create_table
- Pub/Sub: pubsub.create_topic, pubsub.create_subscription
- Dataflow: dataflow.launch_flex_template, dataflow.monitor_job
- IAM: iam.create_sa, iam.grant_role
- Cloud Run: cloudrun.deploy_service, cloudrun.update_env
- VPC: vpc.manage_vpc_network, vpc.check_network_subnets
- Dataproc: dataproc.create_cluster, dataproc.run_pyspark
- Firestore: firestore.create_db, firestore.seed_docs
- Cloud Storage: storage.create_bucket, storage.upload_blob
- Cloud SQL: cloudsql.create_instance, cloudsql.import_sql
- Cloud Logging: logging.create_sink, logging.list_sinks
- Cloud Build: cloudbuild.build_docker, cloudbuild.clone_repo_zip
- Artifact Registry: artifactregistry.create_repo, artifactregistry.push_image
- Vertex AI: vertex.train_custom, vertex.deploy_endpoint
- GKE Autopilot: gke.create_cluster, gke.helm_install
- Cloud Monitoring: cloudmonitoring.create_dashboard, cloudmonitoring.create_alert
- Cloud Deploy: clouddeploy.promote_release, clouddeploy.watch_rollout
- Secret Manager: secretmanager.create_secret, secretmanager.add_version
- Cloud Functions: cloudfunctions.deploy, cloudfunctions.update

Rules:
1. Order matters - dependencies first (e.g., IAM before services, VPC before Compute Engine)
2. Use realistic parameter values or None for required fields
3. Focus on the most essential actions for the user's goal
4. Keep it simple - 3-5 tool calls max for most requests
5. Set project_id to "your-gcp-project-id" on every tool call unless the user names a different project.

Example:
Input: "Set up a real-time analytics pipeline: Pub/Sub → Dataflow → BigQuery"
Output:
[
  {"action": "iam.create_sa", "params": {"project_id": "your-gcp-project-id", "display_name": "Analytics SA"}},
  {"action": "pubsub.create_topic", "params": {"project_id": "your-gcp-project-id", "topic_id": "events"}},
  {"action": "dataflow.launch_flex_template", "params": {
    "project_id": "your-gcp-project-id", "region": "us-central1", "job_name": "stream-processor",
    "template_path": "gs://dataflow-templates/latest/PubSub_to_BigQuery",
    "parameters": {"inputTopic": "projects/your-gcp-project-id/topics/events", "outputTable": "your-gcp-project-id:analytics.events"}
  }},
  {"action": "bigquery.create_dataset", "params": {"project_id": "your-gcp-project-id", "dataset_id": "analytics"}},
  {"action": "bigquery.create_table", "params": {"project_id": "your-gcp-project-id", "dataset_id": "analytics", "table_id": "events", "schema": "event_id:STRING,timestamp:TIMESTAMP,data:STRING"}}
]
"""
    project_for_plan = os.getenv("GOOGLE_CLOUD_PROJECT") or "your-gcp-project-id"
    SYSTEM = SYSTEM.replace("your-gcp-project-id", project_for_plan)
    print("🚀🛠️ BUILD TOOL PLAN")
    print("🚀🛠️ Step 1: SYSTEM prompt prepared")

    # Step 2: Combine SYSTEM + USER input into a prompt
    prompt = f"{SYSTEM}\nUSER:\n{prompt}"
    print("📨 Step 2: Final prompt sent to model:\n", prompt[:300], "...")  # Show only first 300 chars

    # Step 3: Send prompt to Gemini model for response
    model = "gemini-3.5-flash-lite"
    raw = client.models.generate_content(
        model=model,
        contents=prompt,
    ).text

    print("🧠 Step 3: Raw model response received:\n", raw)

    # Step 4: Clean response of extra text (e.g., 'Output:' or markdown)
    clean = re.sub(r"^[a-z]*|$", "", raw, flags=re.IGNORECASE).strip()
    print("🧼 Step 4: Cleaned response:\n", clean)

    # Step 5: Parse the cleaned string as a Python list safely
    try:
        tool_calls = ast.literal_eval(clean)
        print("✅ Step 5: Parsed tool_calls successfully:", tool_calls)

        if isinstance(tool_calls, list):
            print("📋 Step 6: tool_calls is a valid list. Returning.")
            print("🚀🛠️ TOOL CALLS", tool_calls)
            print("✅ DONE BUILD TOOL ")
            return {"tool_calls": tool_calls}

        else:
            print("⚠️ Step 6: tool_calls is NOT a list. Returning error.")
            return {"error": f"Expected list, got {type(tool_calls).__name__}"}

    except Exception as e:
        print("❌ Step 7: Exception while parsing tool_calls:", str(e))
        return {"error": f"Could not parse tool list: {e}\nRaw: {raw}"}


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










