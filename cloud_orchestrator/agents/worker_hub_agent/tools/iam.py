import re
import subprocess
import datetime
from google.adk.tools.function_tool import FunctionTool

def _sa_id(display_name: str) -> str:
    """Turn a display name into a service-account id (6–30 chars)."""
    raw = re.sub(r"[^a-z0-9-]", "-", (display_name or "app-sa").lower())
    raw = re.sub(r"-+", "-", raw).strip("-")
    if not raw or not raw[0].isalpha():
        raw = f"sa-{raw}".strip("-")
    raw = raw[:30].strip("-")
    if len(raw) < 6:
        raw = f"{raw}-account"[:30]
    return raw

@FunctionTool
def create_sa(project_id: str, display_name: str = "Pub/Sub Service Account") -> dict:
    """Create a service account and bind Pub/Sub Publisher role to it."""
    
    try:
        sa_name = _sa_id(display_name)
        sa_email = f"{sa_name}@{project_id}.iam.gserviceaccount.com"

        # Step 0: Enable necessary APIs
        subprocess.run([
            "gcloud", "services", "enable", "iam.googleapis.com", "--project", project_id
        ], check=True)
        subprocess.run([
            "gcloud", "services", "enable", "pubsub.googleapis.com", "--project", project_id
        ], check=True)

        # Step 1: Create the service account (ok if it already exists)
        create = subprocess.run(
            [
                "gcloud", "iam", "service-accounts", "create", sa_name,
                "--description=Publishes messages to Pub/Sub",
                f"--display-name={display_name}",
                "--project", project_id,
            ],
            capture_output=True,
            text=True,
        )
        existed = create.returncode != 0 and (
            "already exists" in (create.stderr or "").lower()
            or "already exists" in (create.stdout or "").lower()
        )
        if create.returncode != 0 and not existed:
            return {
                "error": f"❌ Failed to create SA:\n{create.stderr or create.stdout}",
                "status": "error",
            }

        # Step 2: Bind the Pub/Sub Publisher role
        subprocess.run(
            [
                "gcloud", "projects", "add-iam-policy-binding", project_id,
                f"--member=serviceAccount:{sa_email}",
                "--role=roles/pubsub.publisher",
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        verb = "already existed" if existed else "created"
        return {
            "message": (
                f"✅ Service account '{sa_email}' {verb} and granted "
                f"'roles/pubsub.publisher'."
            ),
            "status": "exists" if existed else "created",
        }

    except subprocess.CalledProcessError as e:
        detail = e.stderr or e.stdout or str(e)
        return {
            "error": f"❌ Command failed with return code {e.returncode}. Details:\n{detail}",
            "status": "error",
        }

@FunctionTool
def grant_role(project_id: str, member: str, role: str) -> dict:
    """
    Grants an IAM role to a member (e.g., service account, user, or group) in the given project.

    Parameters:
    - project_id: GCP project ID
    - member: IAM identity (e.g., serviceAccount:name@project.iam.gserviceaccount.com, user:email, group:email)
    - role: IAM role to grant (e.g., roles/pubsub.publisher)
    """
    try:
        # Step 0: Enable necessary APIs
        subprocess.run([
            "gcloud", "services", "enable", "iam.googleapis.com", "--project", project_id
        ], check=True)
        subprocess.run([
            "gcloud", "services", "enable", "pubsub.googleapis.com", "--project", project_id
        ], check=True)
        subprocess.run([
            "gcloud", "projects", "add-iam-policy-binding", project_id,
            f"--member={member}",
            f"--role={role}"
        ], check=True)

        return {
            "message": f"✅ Role '{role}' successfully granted to '{member}' in project '{project_id}'."
        }

    except subprocess.CalledProcessError as e:
        return {
            "error": f"❌ Failed to grant role. Details:\n{e}"
        }

@FunctionTool
def delete_sa(project_id: str, sa_name: str = "pubsub-sa-SWAPNITA011") -> dict:
    """
    Deletes a service account from the specified GCP project.

    Parameters:
    - project_id: GCP project ID
    - sa_name: Name of the service account (default is "pubsub-sa-SWAPNITA011")
    """
    try:
        sa_email = f"{sa_name}@{project_id}.iam.gserviceaccount.com"

        # Step 0: Ensure IAM API is enabled
        subprocess.run([
            "gcloud", "services", "enable", "iam.googleapis.com", "--project", project_id
        ], check=True)

        # Step 1: Delete the service account
        subprocess.run([
            "gcloud", "iam", "service-accounts", "delete", sa_email,
            "--quiet",
            "--project", project_id
        ], check=True)

        return {
            "message": f"🗑️ Service account '{sa_email}' deleted successfully."
        }

    except subprocess.CalledProcessError as e:
        return {
            "error": f"❌ Failed to delete service account. Details:\n{e}"
        }