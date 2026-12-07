import os

import vertexai
from vertexai.preview.reasoning_engines import AdkApp

from cloud_orchestrator.agents.planner_agent import agent
from cloud_orchestrator.load_env import load_repo_env

load_repo_env()

project = os.environ.get("GOOGLE_CLOUD_PROJECT")
location = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")
if not project:
    raise SystemExit(
        "Set GOOGLE_CLOUD_PROJECT in the .env file at the cloud-orchestrator repo root."
    )
staging_bucket = os.environ.get("STAGING_BUCKET") or f"gs://{project}-adk-staging"

vertexai.init(
    project=project,
    location=location,
    staging_bucket=staging_bucket,
)

app = AdkApp(
    agent=agent.root_agent,
    enable_tracing=True,
)
if __name__ == "__main__":
    for ev in agent.root_agent.run(
            user_id="local-tester",
            message="Spin up a Compute-Engine VM and point a Cloud Run service to it"):
        if ev.is_final_response():
            print(ev.content.parts[0].text)
