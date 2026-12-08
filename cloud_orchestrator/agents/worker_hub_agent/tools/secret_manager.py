import os
import subprocess
import tempfile
from typing import Dict, List

from google.adk.tools import FunctionTool


def _gcloud(cmd: List[str]) -> str:
    """Helper function to execute gcloud commands."""
    return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)


def _write_secret_file(data: str) -> str:
    """Write secret bytes to a closed temp file so Windows can open it."""
    handle = tempfile.NamedTemporaryFile("w+", suffix=".txt", delete=False)
    try:
        handle.write(data)
        handle.flush()
        path = handle.name
    finally:
        handle.close()
    return path


@FunctionTool
def create_secret(
    project_id: str,
    secret_id: str,
    data: str,
    replication_policy: str = "automatic",
) -> Dict[str, str]:
    """
    Create a new secret in Google Cloud Secret Manager.
    The secret value is added as the initial version.
    """
    path = None
    try:
        _gcloud([
            "gcloud", "services", "enable", "secretmanager.googleapis.com",
            f"--project={project_id}",
        ])
        _gcloud([
            "gcloud", "secrets", "create", secret_id,
            f"--project={project_id}",
            f"--replication-policy={replication_policy}",
            "--format=value(name)",
        ])
        path = _write_secret_file(data)
        version_name = _gcloud([
            "gcloud", "secrets", "versions", "add", secret_id,
            f"--project={project_id}",
            f"--data-file={path}",
            "--format=value(name)",
        ]).strip()
        return {
            "status": "success",
            "message": f"✅ Secret '{secret_id}' created and version added.",
            "secret_name": secret_id,
            "version_name": version_name,
        }
    except subprocess.CalledProcessError as e:
        detail = (e.output or str(e)).strip()
        low = detail.lower()
        # Secret already exists — add a new version with the provided data.
        if "already exists" in low or "409" in low:
            try:
                if path is None:
                    path = _write_secret_file(data)
                version_name = _gcloud([
                    "gcloud", "secrets", "versions", "add", secret_id,
                    f"--project={project_id}",
                    f"--data-file={path}",
                    "--format=value(name)",
                ]).strip()
                return {
                    "status": "exists",
                    "message": (
                        f"✅ Secret '{secret_id}' already existed; "
                        f"added a new version."
                    ),
                    "secret_name": secret_id,
                    "version_name": version_name,
                }
            except Exception as inner:
                return {
                    "status": "error",
                    "error_message": str(inner),
                    "message": f"❌ Secret exists but version add failed: {inner}",
                }
        return {
            "status": "error",
            "error_message": detail,
            "message": f"❌ {detail}",
        }
    except Exception as e:
        return {
            "status": "error",
            "error_message": str(e),
            "message": f"❌ {e}",
        }
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


@FunctionTool
def add_version(
    project_id: str,
    secret_id: str,
    data: str,
) -> Dict[str, str]:
    """
    Add a new version to an existing secret in Google Cloud Secret Manager.
    """
    path = None
    try:
        path = _write_secret_file(data)
        version_name = _gcloud([
            "gcloud", "secrets", "versions", "add", secret_id,
            f"--project={project_id}",
            f"--data-file={path}",
            "--format=value(name)",
        ]).strip()
        return {"status": "success", "secret_name": secret_id, "version_name": version_name}
    except subprocess.CalledProcessError as e:
        return {"status": "error", "error_message": (e.output or str(e)).strip()}
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


def get_tools():
    return [create_secret, add_version]
