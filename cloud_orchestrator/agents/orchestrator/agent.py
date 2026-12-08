"""
The full Cloud Orchestrator app.

Open **orchestrator** in the ADK web UI.
One user message runs Planner, then Guard, then Worker Hub, then stops.
There is no transfer_to_agent between them and no mega "provision" tool.
"""

import pathlib
import sys
from typing import AsyncGenerator

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events.event import Event
from typing_extensions import override

from cloud_orchestrator.agents.planner_agent.tools import win_cli  # noqa: F401
from cloud_orchestrator.agents.planner_agent.agent import make_planner_agent
from cloud_orchestrator.agents.guard_agent.guard import make_guard_agent
from cloud_orchestrator.agents.worker_hub_agent.agent import make_worker_hub_agent


class Orchestrator(BaseAgent):
    """Runs Planner, then Guard, then Worker Hub. Each runs at most once."""

    @override
    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        planner, guard, worker = self.sub_agents

        async for event in planner.run_async(ctx):
            yield event

        state = ctx.session.state
        if state.get("needs_clarification"):
            return
        if not state.get("planned_tool_calls"):
            return

        # Status / chat-only turns: planner answered without a fresh create intent.
        if state.get("create_resources") is False and state.get("worker_results"):
            return

        async for event in guard.run_async(ctx):
            yield event

        state = ctx.session.state
        if str(state.get("guard_status") or "").upper() == "BLOCK":
            return
        if state.get("needs_clarification"):
            return
        if state.get("create_resources") is False:
            return

        async for event in worker.run_async(ctx):
            yield event

    @override
    async def _run_live_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        async for event in self._run_async_impl(ctx):
            yield event


root_agent = Orchestrator(
    name="orchestrator",
    description=(
        "Runs Planner, then Guard, then Worker Hub once per message. "
        "Does not transfer between agents."
    ),
    sub_agents=[
        make_planner_agent(),
        make_guard_agent(),
        make_worker_hub_agent(),
    ],
)

print("✅ Cloud Orchestrator ready: Planner → Guard → Worker Hub (no provision mega-tool)")
