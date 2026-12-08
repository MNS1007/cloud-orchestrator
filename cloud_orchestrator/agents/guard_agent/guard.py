# guard.py
from google.adk.agents import Agent
from .tools.check import check_budget, check_quota, fetch_budget_list, enable_service_api
from .tools.review_plan import review_planned_tool_calls


def make_guard_agent() -> Agent:
    """Fresh Guard instance."""
    return Agent(
        name="guard_agent_v1",
        model="gemini-3.5-flash-lite",
        description="Checks budget and quota for the planner's tool-call list before the Worker Hub creates anything.",
        instruction=(
            "You are the Guard in the Cloud Orchestrator. The Planner should already have a tool-call list.\n"
            "Never call transfer_to_agent. Reply with OK, WARN, or BLOCK and stop.\n\n"
            "Steps:\n"
            "1. Call review_planned_tool_calls(). It reads the planner list from the session, "
            "checks quota, and checks budget when BILLING_ACCOUNT_ID is set.\n"
            "2. If the result says there is no plan or the Planner is waiting for user answers, "
            "reply WARN and say the Worker Hub must wait — do not invent a plan.\n"
            "3. You may also call check_budget, check_quota, fetch_budget_list, or enable_service_api "
            "if you need more detail. Ask the user for a billing account id if budget check is needed "
            "and BILLING_ACCOUNT_ID is not set — do not invent one.\n"
            "4. Your final reply must start with exactly one of: OK / WARN / BLOCK.\n"
            "5. Then print the tool message verbatim, including Markdown, line breaks, and symbols.\n\n"
            "If status is BLOCK, say clearly that the Worker Hub must not create resources.\n"
            "If status is OK or WARN with a real plan, say the Worker Hub may proceed."
        ),
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
        tools=[
            review_planned_tool_calls,
            check_budget,
            check_quota,
            fetch_budget_list,
            enable_service_api,
        ],
    )


guard_agent = make_guard_agent()
root_agent = guard_agent
print(f"✅ Agent '{guard_agent.name}' created using model gemini-3.5-flash-lite")
