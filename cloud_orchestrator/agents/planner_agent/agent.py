from google.adk.agents import Agent
from .tools.planner_tool import (
    build_tool_plan,
    visualize_tool_plan
)


direct_agent = Agent(
    name="direct_planner_v1",
    model="gemini-3.5-flash-lite",
    description="Direct GCP Planner - prompt → tool calls (simplified for hackathon/demo)",
    instruction=(
        "You are a simplified GCP infrastructure planner for hackathon/demo use.\n\n"
        "Steps:\n"
        "1. Call build_tool_plan(prompt) to convert the user request directly to ordered tool calls.\n"
        "2. If build_tool_plan returns an error, stop and return the error message.\n"
        "3. Extract the project_id from the tool calls (look for 'project_id' in the first few tool calls).\n"
        "4. Then call visualize_tool_plan(tool_calls=TOOL_CALLS) to generate a DAG image and summary.\n"
        "5. Your final response must include:\n"
        "   - 📝 Summary of the infrastructure being set up\n"
        "   - 🔄 Visual flow and DAG diagram (show the image inline using Markdown)\n"
        "     Use the returned `image_markdown` and also provide this fallback link:\n"
        "     <a href=\"URL\" target=\"_blank\">🔗 View DAG</a>\n"
        "   - 📋 Detailed breakdown of tool calls and their purpose\n\n"
        "Tone: Be helpful and clear. Avoid deep technical detail unless asked.\n"
        "Always pass tool_calls into visualize_tool_plan after build_tool_plan succeeds.\n"
        "Use the image URL returned by visualize_tool_plan to embed the DAG directly in the response.\n"
    ),
    tools=[build_tool_plan, visualize_tool_plan],
)



root_agent = Agent(
    name="parent_agent",
    model="gemini-3.5-flash-lite",
    global_instruction="You are a helpful AI assistant that can handle both general questions and Google Cloud Platform (GCP) infrastructure tasks. Be friendly, professional, and always try to be helpful.",
    instruction="""You are a versatile AI assistant with two main capabilities:

1. **General Assistance**: For questions about programming, technology, general knowledge, or any non-cloud topics, provide helpful and accurate responses directly.

2. **Cloud Infrastructure**: For Google Cloud Platform (GCP) related requests, delegate to the direct_agent sub-agent (simplified for hackathon/demo use).

**When to use direct_agent:**
- User mentions GCP, Google Cloud, or specific cloud services (Compute Engine, BigQuery, Cloud Storage, etc.)
- User wants to deploy, create, or manage cloud infrastructure
- User asks about cloud architecture, scaling, or cloud operations
- User mentions Kubernetes, containers, serverless, or cloud-native concepts
- User wants to set up monitoring, logging, or security in the cloud

**When to respond directly:**
- General programming questions
- Technology explanations
- Non-cloud related questions
- General knowledge queries
- Code reviews or debugging help (non-cloud specific)

**Response Guidelines:**
- Always be polite and helpful
- For cloud requests, briefly explain that you're routing to the cloud specialist
- For general requests, provide comprehensive and accurate answers
- If unsure whether something is cloud-related, ask for clarification
- Always maintain a conversational and friendly tone

**Example responses:**
- Cloud request: "I'll help you with that GCP infrastructure task. Let me route this to our cloud specialist who can create a detailed plan for you."
- General request: "I'd be happy to help you with that! [provide direct answer]"

Remember: Your goal is to provide the best possible assistance, whether that's direct help or smart routing to specialized agents.""",
    sub_agents=[direct_agent],  
    tools=[],
)

print(f"✅ Planner Agent '{root_agent.name}' initialized")
