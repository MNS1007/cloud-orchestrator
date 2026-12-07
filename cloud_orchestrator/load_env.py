"""Load the .env file that lives in the git repo root."""

import os
from pathlib import Path

from dotenv import load_dotenv

# cloud_orchestrator/load_env.py -> parents[1] is the cloud-orchestrator repo root.
REPO_ROOT = Path(__file__).resolve().parents[1]


def load_repo_env() -> Path:
    """Load repo-root .env and expand a relative service-account path."""
    load_dotenv(REPO_ROOT / ".env")
    creds = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if creds and not os.path.isabs(creds):
        resolved = (REPO_ROOT / creds).resolve()
        if resolved.exists():
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(resolved)
    return REPO_ROOT
