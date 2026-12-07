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

You talk to the planner. It reads a list of what it can do and asks Gemini for the steps. The guard checks quota and budget. The worker hub then hands the work to the GKE agent, the Vertex AI agent, or the other service tools. A solid arrow in the picture is an action. A dashed arrow is a lookup.

![The Cloud Orchestrator. You talk to the planner. It reads the capabilities list and asks Gemini. The guard checks quota and budget. The worker hub hands work to GKE, Vertex AI, or the other service tools.](docs/architecture.png)

## How a sentence becomes a plan

You type plain English. Gemini reads it. Python turns the answer into a list, a picture, or a `gcloud` command.

1. **Pick an agent.** Start with `planner_agent`. The order in `cloud_orchestrator/agents/__init__.py` is planner, then guard, then worker hub. The web page lists them separately, so you open each one yourself.

2. **The front agent chooses who answers.** Its rules are the `instruction` on `root_agent` in `cloud_orchestrator/agents/planner_agent/agent.py`. A Google Cloud request goes to `direct_planner_v1`. A general question is answered there. When it is not sure the question is about the cloud, it asks you.

3. **The planner writes tool calls.** `direct_planner_v1` calls `build_tool_plan` in `cloud_orchestrator/agents/planner_agent/tools/planner_tool.py`. That function sends your sentence to Gemini with a system prompt, the `SYSTEM` string in the same function. The prompt is the allowed menu: `storage.create_bucket`, `pubsub.create_topic`, and the rest. Gemini replies with a Python list, dependencies first (an account before the thing that uses it). The code parses the list. This step only writes the plan.

   When you leave the project id out, the tool uses `GOOGLE_CLOUD_PROJECT` from `.env`. When you leave names out, Gemini picks short ones. GKE and Vertex are the agents that wait: their instructions say to have a project id, a name, and a region before they run a tool. The worker hub asks, after a task, whether you want anything else.

4. **The same agent draws the DAG.** It then calls `visualize_tool_plan`. The DAG is a picture of those steps in order: one box per tool call, an arrow from step 1 to step 2. The picture is uploaded to `YOUR_PROJECT_ID-dag-images`. That bucket is what this screen creates. The mailbox, the database, and the page stay on the plan until a worker runs them.

5. **The guard checks money and quota.** Open `guard_agent`. Its rules are in `cloud_orchestrator/agents/guard_agent/guard.py`. It calls `check_budget` and `check_quota` in `guard_agent/tools/check.py`. Those run `gcloud` and answer **OK**, **WARN**, or **BLOCK**. Give it your project id when you want that check.

6. **A worker runs the command.** Open `worker_hub_agent`, `vertex_ai_agent`, or `gke_worker_agent`. Each tool is a Python function that runs `gcloud`. A mailbox, in `worker_hub_agent/tools/pubsub.py`, is:

   ```text
   gcloud pubsub topics create TOPIC_ID --project PROJECT_ID
   ```

   The hub you open locally is wired for a Secret Manager secret, a Monitoring dashboard, and a Cloud SQL query. See `worker_hub_agent/agent.py`. The other service files live in `worker_hub_agent/tools/`. The full menu, with the required fields for each action, is `cloud_orchestrator/agents/capabilities.yaml`.

**Why several agents.** The planner only writes the list. The guard only checks spend and quota. Each worker only sees the commands for its own job, so Gemini picks from a short list. ADK is what lets a parent read a short description and hand the sentence to that specialist. Picking the agent in the UI is the sure way to land on the right one.

## Tech stack

![Hackathon stack card: Gemini, ADK, Google Cloud, Python, and Pub/Sub with Cloud Functions.](docs/tech-stack.png)

| Piece | What it is in this repo |
| --- | --- |
| Gemini | Reads your sentence and the system prompt, then picks the next tool. The card says Gemini 2.5 Flash. This repo calls **gemini-3.5-flash-lite**, because 2.5 Flash was shut down. |
| ADK | Hosts the agents and the chat page at http://127.0.0.1:8000/dev-ui/. |
| Python | The agent files, the tool functions, and the DAG drawing. |
| Google Cloud | Where a worker runs the plan, through the `gcloud` CLI. |
| Catalog | `capabilities.yaml` lists every action. The planner's system prompt is the short version of that list. |

## The agents

| Agent | What you open in the UI | What it does |
| --- | --- | --- |
| Planner | `planner_agent` | Reads your sentence, picks the services, orders them, and draws the diagram. Start here. |
| Guard | `guard_agent` | Checks quota and budget before anything expensive is created. See [PLANNER_GUARD_INTEGRATION.md](cloud_orchestrator/PLANNER_GUARD_INTEGRATION.md). |
| Worker hub | `worker_hub_agent` | Carries out work. In the local UI it can create a Secret Manager secret, a Monitoring dashboard, and run a Cloud SQL query. |
| Vertex AI | `vertex_ai_agent` | Training and deployment requests for Vertex AI. |
| GKE | `gke_worker_agent` | Kubernetes cluster requests. These cost money. Skip them for a first test. |

The planner knows these areas. You do not have to name the products. Talk about files, mailboxes, records, passwords, and pages.

- **Infrastructure:** virtual machines, networks, accounts, file storage, SQL databases
- **Data and ML:** tables, model training, Spark clusters, document databases, streaming jobs
- **DevOps:** builds, container storage, rollouts, websites, passwords
- **Operations:** dashboards, logs, message mailboxes, budgets, quotas

The same path, with the login steps beside it, is in [SETUP.md](SETUP.md#2-from-a-sentence-to-google-cloud).

## Project Structure

```
cloud-orchestrator/            # git repo — run commands here
├── cloud_orchestrator/        # Python package (underscore required)
│   └── agents/                # planner, guard, and worker agents
├── docs/                      # architecture and stack pictures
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
