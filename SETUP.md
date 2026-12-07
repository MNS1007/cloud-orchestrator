# Run Cloud Orchestrator locally

**Last updated:** December 6, 2026

This file has two different jobs. The headings below keep them apart.

| Heading | Who it is for |
| --- | --- |
| [Get your laptop ready](#1-get-your-laptop-ready) | You, once, before the app runs. Login, APIs, the key, and the start command. |
| [From a sentence to Google Cloud](#2-from-a-sentence-to-google-cloud) | What the agents do after you type a normal sentence. |
| [The in-app sign-in demo](#3-the-in-app-sign-in-demo) | The optional path where the app itself walks someone through Google login and picking a project. |

What each agent is for is in [README.md](README.md). Putting the app on the internet is in [DEPLOYMENT.md](DEPLOYMENT.md).

## 1. Get your laptop ready

### What you already need

- A Google Cloud project with billing on. You must be able to turn APIs on. Owner is enough.
- [Google Cloud SDK](https://cloud.google.com/sdk/docs/install) (`gcloud`).
- Python 3.11.

You will create one service account and give it two roles:

- **Vertex AI User**, so the agents can call `gemini-3.5-flash-lite`
- **Storage Admin**, so the planner can save the diagram and make a link

Search the role picker for `Vertex AI User`. Skip anything named Custom Code.

### Two folder names

| Name | What it is |
| --- | --- |
| `cloud-orchestrator` | This git repository. Run every command in this file from here. |
| `cloud_orchestrator` | The Python package inside that repo. Python cannot use a hyphen in an import name. Do not start the app from inside it. |

```text
cloud-orchestrator/                 <- you are here
├── .env                            <- your local config, not committed
├── .env.example
├── creds/worker.json               <- your key, not committed
├── SETUP.md
└── cloud_orchestrator/             <- Python package
    └── agents/
```

There is one `.env` and one `creds/worker.json`, both in `cloud-orchestrator`. Do not add a second copy inside `cloud_orchestrator`.

### Sign in, turn on APIs, and make a key

The rest of this guide calls your project id `YOUR_PROJECT_ID`.

1. Sign in. `gcloud auth login` is for the terminal. `gcloud auth application-default login` is what the Python code uses. Do both.

```powershell
gcloud auth login
gcloud auth application-default login
gcloud config set project YOUR_PROJECT_ID
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

2. Turn on the APIs the planner calls.

```powershell
gcloud services enable aiplatform.googleapis.com storage.googleapis.com cloudresourcemanager.googleapis.com iam.googleapis.com --project=YOUR_PROJECT_ID
```

3. In the console, open **IAM & Admin → Service Accounts → Create service account**. Name it `planner-worker`. Grant **Vertex AI User** (`roles/aiplatform.user`) and **Storage Admin** (`roles/storage.admin`).

4. Open that account, then **Keys → Add key → Create new key → JSON**. Save the file as `cloud-orchestrator/creds/worker.json`. The file must start with `{`. Do not commit it.

If a call fails with `PERMISSION_DENIED`, add **Vertex AI User** to the Google account you logged in with as well.

### Fill in `.env` and install

From the `cloud-orchestrator` folder:

```powershell
cd C:\path\to\cloud-orchestrator
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Edit `.env`:

```text
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID
GOOGLE_CLOUD_LOCATION=global
GOOGLE_APPLICATION_CREDENTIALS=creds/worker.json
```

`GOOGLE_CLOUD_LOCATION` stays `global`. That is where Vertex serves `gemini-3.5-flash-lite`. Storage buckets the planner creates still go to `us-central1`.

On macOS or Linux, activate the venv with `source .venv/bin/activate` and copy the example with `cp .env.example .env`.

### Start the app

Stay in `cloud-orchestrator`:

```powershell
adk web cloud_orchestrator/agents
```

Open http://127.0.0.1:8000/dev-ui/ and choose **planner_agent**.

`cd cloud_orchestrator` and then `adk web agents` is the wrong folder for `.env` and the key. After you change `.env` or replace the key, stop the server and start it again.

### A prompt to paste

Use the prompt in the [README](README.md#try-it). A good reply has a summary, about seven steps, and a diagram link. The image goes to a bucket named `YOUR_PROJECT_ID-dag-images` unless you set `DAG_BUCKET` in `.env`. The link expires after about 15 minutes.

A shorter check:

```text
In Google Cloud project YOUR_PROJECT_ID, region us-central1, plan only this: create one Cloud Storage bucket named YOUR_PROJECT_ID-demo-bucket. Put project_id YOUR_PROJECT_ID on every tool call. Do not plan VMs, GKE, BigQuery, or Dataflow.
```

### When something fails

| What you see | What to check |
| --- | --- |
| `could not find default credentials` | Run `gcloud auth application-default login` again, and confirm `creds/worker.json` is the path in `.env`. |
| `PERMISSION_DENIED` on `aiplatform` | The service account and your user need **Vertex AI User**. |
| `PERMISSION_DENIED` on storage, or the signed URL fails | The service account needs **Storage Admin**. The JSON file must start with `{`. |
| Plans name some other project | `GOOGLE_CLOUD_PROJECT` in the repo-root `.env`, then restart `adk web`. |
| `cd cloud-orchestrator` fails | You are already in it. The inner folder is `cloud_orchestrator`. |
| Quota or API-not-enabled errors | `gcloud auth application-default set-quota-project YOUR_PROJECT_ID` and the `gcloud services enable` command above. |
| `gcloud` is not found | Install the Google Cloud SDK. |
| No projects listed | Create one, or check that the logged-in account can see it. `gcloud projects list` and `gcloud auth list` show what the terminal can see. |

## 2. From a sentence to Google Cloud

This is the path after you press send in **planner_agent**. Nothing above this heading is required to understand it.

1. You type a normal sentence, for example "I want a place to store files and a mailbox for events."
2. The front agent reads it. If it is about Google Cloud, it hands the sentence to the planner. If it is a general question, it answers itself.
3. The planner sends your sentence to `gemini-3.5-flash-lite`, along with the list of services it knows. The model answers with an ordered list of steps, such as create an account, then a bucket, then a mailbox.
4. The planner draws those steps as a diagram, uploads the picture to the `YOUR_PROJECT_ID-dag-images` bucket, and shows you the summary, the picture, and what each step is for.
5. The guard can check quota and budget before anyone treats that plan as safe to run. The details are in [PLANNER_GUARD_INTEGRATION.md](cloud_orchestrator/PLANNER_GUARD_INTEGRATION.md).
6. The worker hub is the part that creates resources. Open **worker_hub_agent** for that. It can create a secret and a monitoring dashboard. The planner screen stops at the plan and the picture.

## 3. The in-app sign-in demo

This is separate from section 1. Section 1 is you preparing the laptop. This section is the app talking a user through Google login and choosing a project, then planning.

You can start that conversation with:

```text
I need to set up cloud
Help me with GCP setup
I want to authenticate with Google Cloud
```

The app then:

1. Checks whether `gcloud auth login` has been done. If not, it tells the user to run it.
2. Lists the Google Cloud projects that account can see.
3. Lets the user pick a project, type a project id, or create one, and sets that project as active.
4. Moves on to planning when the user asks for something, for example "Set up a web application."

To show the checks without the chat UI, from the `cloud_orchestrator` folder:

```powershell
python demo_cloud_setup.py
```

That script checks login, lists projects, and prints the project it would use. The chat tools behind the same flow are `check_gcloud_auth`, `list_gcp_projects`, `create_gcp_project`, `set_active_project`, and `setup_cloud_environment`, in `cloud_orchestrator/agents/auth_agent.py`.
