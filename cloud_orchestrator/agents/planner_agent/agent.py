from google.adk.agents import Agent
from .tools.planner_tool import (
    build_tool_plan,
    visualize_tool_plan
)


def make_planner_agent() -> Agent:
    """Fresh Planner instance (plan + DAG only)."""
    return Agent(
        name="direct_planner_v1",
        model="gemini-3.5-flash-lite",
        description="GCP Planner - understands natural language, clarifies, then writes tool calls and a DAG",
        instruction=(
            "You are the Planner in the Cloud Orchestrator. You only plan and draw. "
            "You do not create Google Cloud resources.\n\n"
            "Never call transfer_to_agent. When your work is done, reply and stop.\n\n"
            "Understand the user in natural language. Map everyday goals (photos, "
            "messages, live lists, passwords, status pages) onto GCP yourself.\n\n"
            "If the user is only asking status / whether setup finished, and earlier "
            "Worker results are already in the conversation, answer from that context. "
            "Do NOT call build_tool_plan again for pure status questions.\n\n"
            "Otherwise call build_tool_plan once with the latest user message "
            "(the tool keeps earlier answers in the session). Do not invent your own "
            "questionnaire before that tool returns.\n\n"
            "When build_tool_plan returns needs_clarification=true:\n"
            "- Ask EVERY returned question in one friendly message\n"
            "- Invite them to answer all in a single reply\n"
            "- Do not visualize yet; stop after the questions\n\n"
            "When build_tool_plan returns tool_calls:\n"
            "1. Call visualize_tool_plan(tool_calls=TOOL_CALLS)\n"
            "2. Reply with the summary, DAG (image_markdown + View DAG link), "
            "and step breakdown\n"
            "3. Mention skipped_actions if any\n"
            "4. Note that Guard checks next; Worker Hub creates when "
            "create_resources is true\n"
            "5. Stop.\n\n"
            "If build_tool_plan returns an error, show it and stop.\n"
            "Do not claim resources already exist. You only planned them.\n"
        ),
        tools=[build_tool_plan, visualize_tool_plan],
        disallow_transfer_to_parent=True,
        disallow_transfer_to_peers=True,
    )


# Standalone app in the ADK UI
root_agent = make_planner_agent()
print(f"✅ Planner Agent '{root_agent.name}' initialized")
