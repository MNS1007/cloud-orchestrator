"""Read the planner list and guard status from the shared session."""

from typing import Any, Dict, Optional

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext


@FunctionTool
def get_planned_tool_calls(tool_context: Optional[ToolContext] = None) -> Dict[str, Any]:
    """
    Return the planner's tool-call list and the guard's status from the session.

    Call this first. If guard_status is BLOCK, create nothing.
    """
    if tool_context is None:
        return {
            "tool_calls": [],
            "guard_status": "WARN",
            "message": "No session state. Ask the user to run the Cloud Orchestrator app.",
        }
    calls = list(tool_context.state.get("planned_tool_calls") or [])
    status = tool_context.state.get("guard_status") or "WARN"
    project_id = tool_context.state.get("planned_project_id") or ""
    needs_clarification = bool(tool_context.state.get("needs_clarification"))
    create_resources = tool_context.state.get("create_resources")
    if create_resources is None:
        create_resources = True
    return {
        "tool_calls": calls,
        "guard_status": status,
        "project_id": project_id,
        "guard_message": tool_context.state.get("guard_message") or "",
        "count": len(calls),
        "needs_clarification": needs_clarification,
        "create_resources": bool(create_resources),
        "skipped_actions": list(tool_context.state.get("skipped_actions") or []),
        "clarification_questions": list(
            tool_context.state.get("clarification_questions") or []
        ),
    }
