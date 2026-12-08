import pathlib
import sys

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from google.adk.agents import Agent

from cloud_orchestrator.agents.planner_agent.tools import win_cli  # noqa: F401
from cloud_orchestrator.agents.worker_hub_agent.tools import plan_state
from cloud_orchestrator.agents.worker_hub_agent.tools.execute_plan import (
    execute_planned_creates,
)

_WORKER_INSTRUCTION = """You are the Worker Hub in the Cloud Orchestrator.
Never call transfer_to_agent. Do not invent resources.

Steps:
1. Call execute_planned_creates() once.
2. Reply with the tool's message and each step's status/detail.
3. Stop.

WARN from the Guard is fine — still create. Only BLOCK means do not create
(execute_planned_creates already enforces that).
"""


def make_worker_hub_agent() -> Agent:
    """Fresh Worker Hub that executes the planned list in code."""
    return Agent(
        name="worker_hub_agent",
        model="gemini-3.5-flash-lite",
        global_instruction="You are the Worker Hub for Google Cloud. You create the resources the Planner listed.",
        description="Creates the resources from the planner's tool-call list after the Guard reviews it.",
        instruction=_WORKER_INSTRUCTION,
        sub_agents=[],
        tools=[
            plan_state.get_planned_tool_calls,
            execute_planned_creates,
        ],
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )


root_agent = make_worker_hub_agent()
print(f"✅ Worker Hub '{root_agent.name}' initialized with {len(root_agent.tools)} tools")
