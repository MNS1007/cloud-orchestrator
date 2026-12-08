"""Run a planner tool-call list with the worker functions that call gcloud."""

import inspect
import os
import pathlib
import sys
from typing import Any, Callable, Dict, List

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[4]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from . import win_cli  # noqa: F401  (makes Windows find gcloud.cmd)

from cloud_orchestrator.agents.gke_worker_agent.tools import gke
from cloud_orchestrator.agents.vertex_ai_agent.tools import vertex
from cloud_orchestrator.agents.worker_hub_agent.tools import (
    bigquery,
    cloud_sql,
    cloud_storage,
    cloudmonitoring,
    computeengine,
    dataflow,
    firestore,
    iam,
    pubsub,
    secret_manager,
)

# Planner action name -> the function that actually runs gcloud.
_ACTIONS: Dict[str, Any] = {
    "storage.create_bucket": cloud_storage.create_bucket,
    "pubsub.create_topic": pubsub.create_topic,
    "pubsub.create_subscription": pubsub.create_subscription,
    "pubsub.publish": pubsub.publish,
    "iam.create_sa": iam.create_sa,
    "iam.grant_role": iam.grant_role,
    "bigquery.create_dataset": bigquery.create_dataset,
    "bigquery.create_table": bigquery.create_table,
    "firestore.create_db": firestore.create_firestore_db,
    "secretmanager.create_secret": secret_manager.create_secret,
    "secretmanager.add_version": secret_manager.add_version,
    "cloudmonitoring.create_dashboard": cloudmonitoring.create_dashboard,
    "cloudmonitoring.create_alert": cloudmonitoring.create_alert,
    "compute.create_vm": computeengine.create_vm,
    "dataflow.launch_flex_template": dataflow.launch_flex_template,
    "dataflow.monitor_job": dataflow.monitor_job,
    "gke.create_cluster": gke.create_cluster,
    "cloudsql.create_instance": cloud_sql.create_sql_instance,
    "vertex.train_custom": vertex.train_custom,
    "vertex.deploy_endpoint": vertex.deploy_endpoint,
}


def _fn(tool: Any) -> Callable:
    return getattr(tool, "func", tool)


def _prepare(action: str, params: Dict[str, Any], project_id: str) -> Dict[str, Any]:
    """Rename planner field names so they match the Python function."""
    ready = dict(params or {})
    ready.setdefault("project_id", project_id)

    if action == "firestore.create_db":
        ready.setdefault("db_name", ready.get("database_id") or ready.get("name"))
        ready.setdefault(
            "location_id",
            ready.get("location") or ready.get("region") or "us-central1",
        )
    elif action == "storage.create_bucket":
        ready.setdefault("location", ready.get("region") or "us-central1")
    elif action in ("secretmanager.create_secret", "secretmanager.add_version"):
        if not ready.get("data"):
            ready["data"] = ready.get("payload") or ready.get("value") or ready.get("secret_data")
        if action == "secretmanager.create_secret" and not ready.get("data"):
            ready["data"] = "replace-me"
    elif action == "cloudmonitoring.create_dashboard":
        ready.setdefault(
            "dashboard_display_name",
            ready.get("dashboard_name") or ready.get("display_name") or "demo-dashboard",
        )
        ready.setdefault("service_name", ready.get("service") or "demo-service")
        ready.setdefault("region", "us-central1")
    elif action == "iam.create_sa":
        ready.setdefault(
            "display_name",
            ready.get("sa_name") or ready.get("account_id") or ready.get("name") or "app-sa",
        )
    elif action == "compute.create_vm":
        region = ready.get("region")
        if "zone" not in ready and isinstance(region, str) and region.count("-") == 1:
            ready["zone"] = f"{region}-a"

    return ready


def _invoke(tool: Any, params: Dict[str, Any]) -> Dict[str, Any]:
    fn = _fn(tool)
    kwargs = {}
    missing = []
    for name, param in inspect.signature(fn).parameters.items():
        if name in ("tool_context", "input_stream"):
            continue
        if name in params and params[name] is not None:
            kwargs[name] = params[name]
        elif param.default is inspect.Parameter.empty:
            missing.append(name)
    if missing:
        return {"status": "skipped", "message": "Needs " + ", ".join(missing)}
    try:
        result = fn(**kwargs)
    except Exception as exc:
        return {"status": "error", "message": str(exc)}
    if isinstance(result, dict):
        return result
    return {"message": str(result)}


def _outcome_status(outcome: Dict[str, Any]) -> str:
    text = " ".join(
        str(outcome.get(key) or "")
        for key in ("message", "error", "error_message")
    ).lower()
    if any(phrase in text for phrase in ("already exist", "already own", "409")):
        return "created"
    status = outcome.get("status")
    if status in ("exists", "created", "success"):
        return "created"
    if status is None:
        if outcome.get("error") or outcome.get("error_message"):
            return "error"
        return "created"
    return str(status)


def execute_tool_plan(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Create the resources in a planner tool-call list.

    Runs the matching gcloud command for each step. Steps with no command,
    and delete steps, are reported and skipped. A step is created only when
    its result has no error.
    """
    if isinstance(tool_calls, dict):
        tool_calls = tool_calls.get("tool_calls") or []
    if isinstance(tool_calls, str):
        return {
            "status": "error",
            "message": "tool_calls must be the list from build_tool_plan, not a string.",
            "results": [],
        }
    if not tool_calls:
        return {"status": "skipped", "message": "No tool calls to run.", "results": []}

    project_id = os.getenv("GOOGLE_CLOUD_PROJECT") or ""
    results = []
    for index, call in enumerate(tool_calls, start=1):
        action = (call or {}).get("action") or ""
        params = (call or {}).get("params") or {}
        if "delete" in action or action.endswith(".pause_service"):
            results.append({
                "step": index,
                "action": action,
                "status": "skipped",
                "message": "Delete and pause steps are not run automatically.",
            })
            continue
        tool = _ACTIONS.get(action)
        if tool is None:
            results.append({
                "step": index,
                "action": action,
                "status": "skipped",
                "message": "No gcloud command is wired for this step.",
            })
            continue
        outcome = _invoke(tool, _prepare(action, params, project_id))
        status = _outcome_status(outcome)
        results.append({**outcome, "step": index, "action": action, "status": status})

    created = [item["action"] for item in results if item["status"] == "created"]
    return {
        "status": "done",
        "created": created,
        "results": results,
        "message": (
            "Created: " + ", ".join(created)
            if created
            else "Nothing was created. See results for the skipped and failed steps."
        ),
    }
