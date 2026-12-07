# Cloud Orchestrator

**Last updated:** December 6, 2026

You describe what you want in plain English. The agents turn that into a Google Cloud plan, check that the plan is safe to run, and can carry pieces of it out.

The write-up is on [Medium](https://medium.com/@swapnita1205/from-cloud-confusion-to-just-ask-how-we-built-ai-agents-that-actually-understand-your-google-a8d0f2c88597). The hackathon page is on [Devpost](https://devpost.com/software/cloud-orchestrator).

Login, APIs, and the service-account key are in [SETUP.md](SETUP.md). Deploying is in [DEPLOYMENT.md](DEPLOYMENT.md).

## Try it

Do the login and key steps in [SETUP.md](SETUP.md) first. Then, from this folder (the git repo, named `cloud-orchestrator`):

```powershell
copy .env.example .env
adk web cloud_orchestrator/agents
```

Open http://127.0.0.1:8000/dev-ui/ and choose **planner_agent**. Paste this, and replace the project id with yours:

```text
I'm new to Google Cloud and I need help setting things up in my project YOUR_PROJECT_ID, in us-central1.

I want a simple events app. Please plan a place to store the files, a mailbox that receives the events, something that listens to that mailbox, a spot to keep the event records, an account the app can use, a safe place for a password, and a page where I can see if it's working. Name everything shifa-demo so I can find it later.

Please don't set up any servers or big clusters. Just show me the plan and the picture of how the pieces connect.
```

A good run answers in a few seconds with a short plan and a diagram. The diagram is saved in a bucket named `YOUR_PROJECT_ID-dag-images`. The picture link expires after about 15 minutes.

That screen plans and draws. It does not create the mailbox, the database, or the page. Creating those is the worker's job, described below.

## How it is built

This was built for the [Google Agent Development Kit (ADK) Hackathon](https://devpost.com/software/cloud-orchestrator). The demo video is here: https://www.youtube.com/watch?v=DC2GKJoG0vY

ADK is Google's toolkit for an app made of several AI helpers. One helper can hand a task to another. That is what lets a sentence go from the planner to the guard to the worker.

The pieces are Python, ADK, Gemini, and Google Cloud. The hackathon used Gemini 2.5 Flash. That model was shut down, so this repo calls **gemini-3.5-flash-lite** on Vertex AI.

You talk to the planner. It reads a list of what it can do, asks Gemini for the steps, and asks the guard to check quota and budget. The worker hub then hands the work to the GKE agent, the Vertex AI agent, or the other service tools.

```mermaid
flowchart TD
  you[You] --> planner[Planner]
  planner --> guard[Guard: quota and budget]
  planner --> worker[Worker hub]
  worker --> gke[GKE]
  worker --> vertex[Vertex AI]
  worker --> other[Other services]
```

| Agent | What you open in the UI | What it does |
| --- | --- | --- |
| Planner | `planner_agent` | Reads your sentence, picks the services, orders them, and draws the diagram. Start here. |
| Guard | `guard_agent` | Checks quota and budget before anything expensive is created. See [PLANNER_GUARD_INTEGRATION.md](cloud_orchestrator/PLANNER_GUARD_INTEGRATION.md). |
| Worker hub | `worker_hub_agent` | Carries out work. In the local UI it can create a Secret Manager secret and a Monitoring dashboard. |
| Vertex AI | `vertex_ai_agent` | Training and deployment requests for Vertex AI. |
| GKE | `gke_worker_agent` | Kubernetes cluster requests. These cost money. Skip them for a first test. |

The planner knows these areas. You do not have to name the products. Talk about files, mailboxes, records, passwords, and pages.

- **Infrastructure:** virtual machines, networks, accounts, file storage, SQL databases
- **Data and ML:** tables, model training, Spark clusters, document databases, streaming jobs
- **DevOps:** builds, container storage, rollouts, websites, passwords
- **Operations:** dashboards, logs, message mailboxes, budgets, quotas

How a sentence becomes that plan is in [SETUP.md](SETUP.md#2-from-a-sentence-to-google-cloud).

## Project Structure

```
cloud-orchestrator/            # git repo — run commands here
├── cloud_orchestrator/        # Python package (underscore required)
│   └── agents/                # planner, guard, and worker agents
├── creds/worker.json          # your key; not committed
├── .env                       # your project id; not committed
├── .env.example
├── SETUP.md                   # how to log in and run
└── requirements.txt
```

## Development Guide

### Adding New Agents

1. Create a new directory in `cloud_orchestrator/agents/`
2. Implement your agent class inheriting from `google.adk.agents.Agent`
3. Add your agent's capabilities to `capabilities.yaml`

Example agent structure:

```python
from google.adk.agents import Agent

class MyAgent(Agent):
    def __init__(self, name: str):
        super().__init__(
            name=name,
            description="Your agent description",
            instruction="Your agent instructions"
        )
```

### Adding New Tools

1. Create a new tool file in the appropriate tools directory
2. Implement your tool class inheriting from `google.adk.tools.function_tool.FunctionTool`
3. Register your tool in the corresponding agent

Example tool structure:

```python
from google.adk.tools.function_tool import FunctionTool

class MyTool(FunctionTool):
    def __init__(self):
        super().__init__(
            name="my_tool",
            description="Tool description",
            function=self.execute,
            parameters={
                "param1": {"type": "string"},
                "param2": {"type": "integer"}
            }
        )

    async def execute(self, param1: str, param2: int):
        # Tool implementation
        pass
```

### Testing Your Changes

From the `cloud-orchestrator` repo root:

```bash
adk web cloud_orchestrator/agents
```

Use the plain-English prompt in [Try it](#try-it). A finished planner reply has a summary, a list of steps, and a diagram link.

## Common Issues

1. **Permission denied.** `GOOGLE_CLOUD_PROJECT` in the repo-root `.env` must be your project. The service account needs Vertex AI User and Storage Admin. The key file is `creds/worker.json`.

2. **Model access.** The agents call `gemini-3.5-flash-lite` on Vertex AI with `GOOGLE_CLOUD_LOCATION=global`. Enable the Vertex AI API and billing on your project. `gemini-2.5-flash` returns 404. Do not switch the code back to it.

3. **Credentials.** One `.env` and one `creds/worker.json`, both in the repo root. Sign in with `gcloud auth login` and `gcloud auth application-default login`. Details are in [SETUP.md](SETUP.md).
