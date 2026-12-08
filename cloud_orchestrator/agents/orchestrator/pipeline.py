"""Deterministic Planner → Guard → Worker pipeline tools for the Orchestrator."""

from typing import Any, Dict, Optional

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

from cloud_orchestrator.agents.planner_agent.tools.planner_tool import (
    build_tool_plan,
    visualize_tool_plan,
)
from cloud_orchestrator.agents.guard_agent.tools.review_plan import (
    review_planned_tool_calls,
)
from cloud_orchestrator.agents.worker_hub_agent.tools.execute_plan import (
    execute_planned_creates,
)


def _call(tool, **kwargs):
    fn = getattr(tool, "func", tool)
    return fn(**kwargs)


@FunctionTool
def provision_cloud_setup(
    setup_brief: str,
    create_resources: bool = True,
    tool_context: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    """
    Run Planner → Guard → Worker Hub for a GCP setup the user already agreed to.

    Call this only after you understand what they want and have the details you
    need (project, region, names/prefix, secrets, create vs plan-only, etc.).
    Pass a clear natural-language brief that includes their original goal and
    every answer they gave you.
    """
    brief = (setup_brief or "").strip()
    if not brief:
        return {
            "status": "need_brief",
            "message": "Pass a natural-language brief describing what to set up.",
        }

    if tool_context is not None:
        tool_context.state["create_resources"] = bool(create_resources)
        # Calling provision means the user wants a setup run — allow execute
        # even if an earlier attempt left worker_results in the session.
        tool_context.state["worker_results"] = []
        tool_context.state["worker_summary"] = ""

    plan = _call(build_tool_plan, prompt=brief, tool_context=tool_context)
    if plan.get("needs_clarification"):
        return {
            "status": "need_more_info",
            "questions": plan.get("questions") or [],
            "message": plan.get("message")
            or "Planner still needs a few details. Ask the user these questions.",
        }
    if plan.get("error"):
        return {"status": "error", "message": plan["error"], "plan": plan}

    tool_calls = plan.get("tool_calls") or []
    if tool_context is not None:
        tool_context.state["create_resources"] = bool(
            plan.get("create_resources", create_resources)
        )

    diagram = {}
    try:
        diagram = _call(visualize_tool_plan, tool_calls=tool_calls)
    except Exception as e:
        diagram = {"message": f"DAG visualization skipped: {e}", "image_markdown": ""}

    review = _call(review_planned_tool_calls, tool_context=tool_context)
    guard_status = str(review.get("status") or "").upper()
    if guard_status == "BLOCK":
        return {
            "status": "blocked",
            "message": review.get("message") or "Guard blocked the plan.",
            "tool_calls": tool_calls,
            "diagram": diagram,
            "guard": review,
        }

    worker = None
    if tool_context is not None and tool_context.state.get("create_resources") is False:
        worker = {
            "status": "skipped",
            "message": "Plan/diagram only — nothing was created.",
            "results": [],
        }
    else:
        worker = _call(execute_planned_creates, tool_context=tool_context)

    return {
        "status": "ok",
        "tool_calls": tool_calls,
        "skipped_actions": plan.get("skipped_actions") or [],
        "create_resources": bool(
            (tool_context.state.get("create_resources") if tool_context else None)
            if tool_context is not None
            else create_resources
        ),
        "diagram": diagram,
        "guard": review,
        "worker": worker,
    }


@FunctionTool
def get_setup_status(
    tool_context: Optional[ToolContext] = None,
) -> Dict[str, Any]:
    """
    Read the latest Planner / Guard / Worker results from this session.
    Use when the user asks whether setup finished, what was created, or what failed.
    """
    if tool_context is None:
        return {"status": "error", "message": "No session state available."}

    state = tool_context.state
    return {
        "status": "ok",
        "original_request": state.get("original_user_request"),
        "needs_clarification": bool(state.get("needs_clarification")),
        "clarification_questions": list(state.get("clarification_questions") or []),
        "planned_tool_calls": list(state.get("planned_tool_calls") or []),
        "create_resources": state.get("create_resources"),
        "guard_status": state.get("guard_status"),
        "guard_message": state.get("guard_message"),
        "worker_summary": state.get("worker_summary"),
        "worker_results": list(state.get("worker_results") or []),
    }
