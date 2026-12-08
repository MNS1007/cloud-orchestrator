"""Turn the planner's tool-call list into a quota/budget review for the Guard."""

import os
from typing import Any, Dict, List, Optional

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

from .check import check_budget, check_quota

# Rough usage the Guard feeds into check_quota for each planner action.
_ACTION_USAGE = {
    "compute.create_vm": {
        "compute.googleapis.com": {"us-central1": {"CPUS": 2, "INSTANCES": 1}},
    },
    "bigquery.create_dataset": {
        "bigquery.googleapis.com": {"global": {"datasets": 1}},
    },
    "bigquery.create_table": {
        "bigquery.googleapis.com": {"global": {"tables": 1}},
    },
    "pubsub.create_topic": {
        "pubsub.googleapis.com": {"global": {"topics": 1}},
    },
    "pubsub.create_subscription": {
        "pubsub.googleapis.com": {"global": {"subscriptions": 1}},
    },
    "storage.create_bucket": {
        "storage.googleapis.com": {"global": {"buckets": 1}},
    },
    "iam.create_sa": {
        "iam.googleapis.com": {"global": {"service-accounts": 1}},
    },
    "firestore.create_db": {
        "firestore.googleapis.com": {"global": {"databases": 1}},
    },
    "secretmanager.create_secret": {
        "secretmanager.googleapis.com": {"global": {"secrets": 1}},
    },
    "gke.create_cluster": {
        "container.googleapis.com": {"us-central1": {"clusters": 1}},
    },
    "cloudsql.create_instance": {
        "sqladmin.googleapis.com": {"us-central1": {"instances": 1}},
    },
    "dataflow.launch_flex_template": {
        "dataflow.googleapis.com": {"us-central1": {"jobs": 1}},
    },
    "vertex.train_custom": {
        "aiplatform.googleapis.com": {"us-central1": {"custom_jobs": 1}},
    },
    "vertex.deploy_endpoint": {
        "aiplatform.googleapis.com": {"us-central1": {"endpoints": 1}},
    },
    "cloudmonitoring.create_dashboard": {
        "monitoring.googleapis.com": {"global": {"dashboards": 1}},
    },
}


def _fn(tool):
    return getattr(tool, "func", tool)


def _merge_usage(into: Dict[str, Any], piece: Dict[str, Any]) -> None:
    for service, regions in piece.items():
        into.setdefault(service, {})
        for region, metrics in regions.items():
            into[service].setdefault(region, {})
            for metric, value in metrics.items():
                into[service][region][metric] = into[service][region].get(metric, 0) + value


def _usage_from_calls(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    planned: Dict[str, Any] = {}
    for call in tool_calls or []:
        action = (call or {}).get("action") or ""
        piece = _ACTION_USAGE.get(action)
        if piece:
            _merge_usage(planned, piece)
    return planned


@FunctionTool
def review_planned_tool_calls(
    tool_context: Optional[ToolContext] = None,
    project_id: str = "",
    billing_account_id: str = "",
) -> Dict[str, Any]:
    """
    Read the planner's tool-call list from the session and check quota
    (and budget when a billing account is given).

    Writes guard_status = OK | WARN | BLOCK on the session for the Worker Hub.
    """
    calls: List[Dict[str, Any]] = []
    if tool_context is not None:
        calls = list(tool_context.state.get("planned_tool_calls") or [])
        project_id = project_id or tool_context.state.get("planned_project_id") or ""

    project_id = project_id or os.getenv("GOOGLE_CLOUD_PROJECT") or ""
    if not project_id:
        result = {
            "status": "BLOCK",
            "message": "❌ No project id. Set GOOGLE_CLOUD_PROJECT or put project_id on the plan.",
            "tool_calls_reviewed": 0,
        }
        if tool_context is not None:
            tool_context.state["guard_status"] = "BLOCK"
        return result

    if tool_context is not None and tool_context.state.get("needs_clarification"):
        questions = tool_context.state.get("clarification_questions") or []
        result = {
            "status": "WARN",
            "message": (
                "⚠️ Planner is waiting for user answers. Worker Hub must not create yet.\n"
                + "\n".join(f"- {q}" for q in questions)
            ),
            "tool_calls_reviewed": 0,
        }
        tool_context.state["guard_status"] = "WARN"
        return result

    if not calls:
        result = {
            "status": "WARN",
            "message": "⚠️ No planned_tool_calls in the session. Ask the planner to run first.",
            "tool_calls_reviewed": 0,
        }
        if tool_context is not None:
            tool_context.state["guard_status"] = "WARN"
        return result

    planned_usage = _usage_from_calls(calls)
    messages = [f"Reviewed {len(calls)} planned steps for project `{project_id}`."]
    statuses = []

    if planned_usage:
        quota = _fn(check_quota)(project_id, planned_usage)
        messages.append(quota.get("message") or str(quota))
        statuses.append(quota.get("status") or "WARN")
    else:
        messages.append(
            "ℹ️ No mapped quota metrics for these actions. "
            "Treating quota as OK for the listed create steps."
        )
        statuses.append("OK")

    billing_account_id = billing_account_id or os.getenv("BILLING_ACCOUNT_ID") or ""
    if billing_account_id:
        budget = _fn(check_budget)(project_id, billing_account_id)
        messages.append(budget.get("message") or str(budget))
        statuses.append(budget.get("status") or "WARN")
    else:
        messages.append(
            "ℹ️ No billing account id, so budget was not checked. "
            "Set BILLING_ACCOUNT_ID in `.env` to enable it."
        )

    overall = "BLOCK" if "BLOCK" in statuses else "WARN" if "WARN" in statuses else "OK"
    if tool_context is not None:
        tool_context.state["guard_status"] = overall
        tool_context.state["guard_message"] = "\n".join(messages)

    return {
        "status": overall,
        "message": "\n".join(messages),
        "tool_calls_reviewed": len(calls),
        "actions": [c.get("action") for c in calls],
    }
