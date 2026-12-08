"""Run the planner's tool-call list without relying on the LLM to pick tools."""

from typing import Any, Dict, List, Optional

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

from cloud_orchestrator.agents.worker_hub_agent.tools import (
    cloud_storage,
    cloudmonitoring,
    firestore,
    iam,
    pubsub,
    secret_manager,
)


def _fn(tool):
    return getattr(tool, "func", tool)


def _clean_value(value: Any) -> Any:
    """Strip labels Flash sometimes prepends, e.g. 'Secret: gcp123#'."""
    if not isinstance(value, str):
        return value
    text = value.strip()
    for prefix in (
        "secret:",
        "secret value:",
        "password:",
        "prefix:",
        "name prefix:",
        "region:",
        "project:",
        "project id:",
    ):
        if text.lower().startswith(prefix):
            return text[len(prefix) :].strip()
    return text


def _normalize(action: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Map planner param aliases onto the worker tool signatures."""
    p = {k: _clean_value(v) for k, v in dict(params or {}).items()}
    project_id = p.get("project_id") or ""

    if action == "storage.create_bucket":
        return {
            "project_id": project_id,
            "bucket_name": p.get("bucket_name")
            or p.get("bucket")
            or p.get("name")
            or "",
            "location": p.get("location") or p.get("region") or "us-central1",
        }

    if action == "pubsub.create_topic":
        return {
            "project_id": project_id,
            "topic_id": p.get("topic_id")
            or p.get("topic_name")
            or p.get("topic")
            or p.get("name")
            or "",
        }

    if action == "pubsub.create_subscription":
        return {
            "project_id": project_id,
            "topic_id": p.get("topic_id")
            or p.get("topic_name")
            or p.get("topic")
            or "",
            "subscription_id": p.get("subscription_id")
            or p.get("subscription_name")
            or p.get("subscription")
            or p.get("name")
            or "",
        }

    if action == "firestore.create_db":
        return {
            "project_id": project_id,
            "location_id": p.get("location_id")
            or p.get("location")
            or p.get("region")
            or "us-central1",
            "db_name": p.get("db_name")
            or p.get("database_id")
            or p.get("database")
            or p.get("name")
            or "app-db",
        }

    if action == "iam.create_sa":
        # Prefer explicit account_id; fall back to display name.
        account = (
            p.get("account_id")
            or p.get("service_account_id")
            or p.get("sa_id")
            or ""
        )
        display = (
            p.get("display_name")
            or account
            or p.get("name")
            or "App Service Account"
        )
        return {
            "project_id": project_id,
            "display_name": display if not account else account,
        }

    if action == "iam.grant_role":
        return {
            "project_id": project_id,
            "member": p.get("member") or "",
            "role": p.get("role") or "",
        }

    if action == "secretmanager.create_secret":
        return {
            "project_id": project_id,
            "secret_id": p.get("secret_id")
            or p.get("secret_name")
            or p.get("name")
            or "",
            "data": _clean_value(
                p.get("data") or p.get("payload") or p.get("value") or ""
            ),
            "replication_policy": p.get("replication_policy") or "automatic",
        }

    if action == "cloudmonitoring.create_dashboard":
        return {
            "project_id": project_id,
            "dashboard_display_name": p.get("dashboard_display_name")
            or p.get("display_name")
            or p.get("dashboard_name")
            or p.get("dashboard_id")
            or p.get("name")
            or "Status Dashboard",
            "service_name": p.get("service_name")
            or p.get("name_prefix")
            or "app",
            "region": p.get("region") or p.get("location") or "us-central1",
        }

    return p


_ACTION_TOOLS = {
    "storage.create_bucket": cloud_storage.create_bucket,
    "pubsub.create_topic": pubsub.create_topic,
    "pubsub.create_subscription": pubsub.create_subscription,
    "firestore.create_db": firestore.create_firestore_db,
    "iam.create_sa": iam.create_sa,
    "iam.grant_role": iam.grant_role,
    "secretmanager.create_secret": secret_manager.create_secret,
    "cloudmonitoring.create_dashboard": cloudmonitoring.create_dashboard,
}

_REQUIRED = {
    "storage.create_bucket": ("project_id", "bucket_name"),
    "pubsub.create_topic": ("project_id", "topic_id"),
    "pubsub.create_subscription": ("project_id", "topic_id", "subscription_id"),
    "firestore.create_db": ("project_id", "db_name"),
    "iam.create_sa": ("project_id", "display_name"),
    "secretmanager.create_secret": ("project_id", "secret_id", "data"),
    "cloudmonitoring.create_dashboard": ("project_id", "dashboard_display_name"),
}


@FunctionTool
def execute_planned_creates(
    tool_context: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    """
    Create every resource on the planner list, in order.

    Skips create when Guard said BLOCK, when create_resources is false,
    or when the planner is still waiting for answers.
    """
    if tool_context is None:
        return {
            "status": "error",
            "message": "No session state. Run this from the Cloud Orchestrator app.",
            "results": [],
        }

    calls: List[Dict[str, Any]] = list(
        tool_context.state.get("planned_tool_calls") or []
    )
    guard_status = (tool_context.state.get("guard_status") or "WARN").upper()
    create_resources = tool_context.state.get("create_resources")
    if create_resources is None:
        create_resources = True
    needs_clarification = bool(tool_context.state.get("needs_clarification"))

    if needs_clarification:
        return {
            "status": "skipped",
            "message": "Planner is still waiting for user answers. Created nothing.",
            "results": [],
        }
    if not calls:
        return {
            "status": "skipped",
            "message": "No planned_tool_calls in the session. Created nothing.",
            "results": [],
        }
    if guard_status == "BLOCK":
        return {
            "status": "blocked",
            "message": "Guard status is BLOCK. Created nothing.",
            "results": [],
        }
    if not create_resources:
        return {
            "status": "skipped",
            "message": "create_resources is false (plan only). Created nothing.",
            "results": [],
        }
    prior = list(tool_context.state.get("worker_results") or [])
    if prior:
        return {
            "status": "already_ran",
            "message": (
                "Worker Hub already ran this plan. "
                + str(tool_context.state.get("worker_summary") or "")
            ),
            "results": prior,
        }

    results: List[Dict[str, Any]] = []
    created = 0
    failed = 0
    skipped = 0

    for i, call in enumerate(calls, start=1):
        if not isinstance(call, dict):
            skipped += 1
            results.append(
                {
                    "step": i,
                    "action": "<invalid>",
                    "status": "skipped",
                    "detail": "Tool call was not a dict.",
                }
            )
            continue

        action = call.get("action") or ""
        tool = _ACTION_TOOLS.get(action)
        if tool is None:
            skipped += 1
            results.append(
                {
                    "step": i,
                    "action": action,
                    "status": "skipped",
                    "detail": "No worker implementation for this action.",
                }
            )
            continue

        kwargs = _normalize(action, call.get("params") or {})
        required = _REQUIRED.get(action, ())
        missing = [k for k in required if not kwargs.get(k)]
        if missing:
            failed += 1
            results.append(
                {
                    "step": i,
                    "action": action,
                    "status": "error",
                    "params": kwargs,
                    "detail": f"Missing required params: {missing}",
                }
            )
            continue

        try:
            out = _fn(tool)(**kwargs)
            text = ""
            if isinstance(out, dict):
                text = str(
                    out.get("message")
                    or out.get("error")
                    or out.get("error_message")
                    or out
                )
                err = bool(out.get("error") or out.get("status") == "error")
            else:
                text = str(out)
                err = False

            low = text.lower()
            status_exists = (
                isinstance(out, dict) and out.get("status") == "exists"
            )
            already = status_exists or (
                "already exists" in low
                or "already own it" in low
                or "409" in low
                or "status': 'exists'" in low
                or '"status": "exists"' in low
            )
            if err and not already:
                failed += 1
                status = "error"
            else:
                created += 1
                status = "exists" if already else "created"

            results.append(
                {
                    "step": i,
                    "action": action,
                    "status": status,
                    "params": kwargs,
                    "detail": text,
                }
            )
        except Exception as e:
            failed += 1
            results.append(
                {
                    "step": i,
                    "action": action,
                    "status": "error",
                    "params": kwargs,
                    "detail": str(e),
                }
            )

    summary = (
        f"Worker Hub finished. created/exists={created}, failed={failed}, skipped={skipped}."
    )
    tool_context.state["worker_results"] = results
    tool_context.state["worker_summary"] = summary
    return {
        "status": "ok" if failed == 0 else "partial",
        "message": summary,
        "results": results,
    }
