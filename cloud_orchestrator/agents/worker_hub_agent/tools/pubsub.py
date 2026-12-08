import subprocess
from google.adk.tools.function_tool import FunctionTool


def _already(text: str) -> bool:
    low = (text or "").lower()
    return "already exists" in low or "409" in low


@FunctionTool
def create_topic(project_id: str, topic_id: str) -> dict:
    """Create a Pub/Sub topic."""
    if not topic_id or not str(topic_id).strip():
        return {"error": "❌ topic_id is required", "status": "error"}
    try:
        subprocess.run(
            [
                "gcloud",
                "pubsub",
                "topics",
                "create",
                topic_id,
                "--project",
                project_id,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return {
            "message": f"✅ Topic '{topic_id}' created in project '{project_id}'."
        }
    except subprocess.CalledProcessError as e:
        detail = e.stderr or e.stdout or str(e)
        if _already(detail):
            return {
                "message": f"✅ Topic '{topic_id}' already exists.",
                "status": "exists",
            }
        return {
            "error": f"❌ Failed to create topic '{topic_id}':\n{detail}",
            "status": "error",
        }


@FunctionTool
def create_subscription(project_id: str, topic_id: str, subscription_id: str) -> dict:
    """Create a Pub/Sub subscription."""
    if not topic_id or not subscription_id:
        return {
            "error": "❌ topic_id and subscription_id are required",
            "status": "error",
        }
    try:
        subprocess.run(
            [
                "gcloud",
                "pubsub",
                "subscriptions",
                "create",
                subscription_id,
                "--topic",
                topic_id,
                "--project",
                project_id,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return {
            "message": (
                f"✅ Subscription '{subscription_id}' created for topic '{topic_id}'."
            )
        }
    except subprocess.CalledProcessError as e:
        detail = e.stderr or e.stdout or str(e)
        if _already(detail):
            return {
                "message": f"✅ Subscription '{subscription_id}' already exists.",
                "status": "exists",
            }
        return {
            "error": f"❌ Failed to create subscription '{subscription_id}':\n{detail}",
            "status": "error",
        }


@FunctionTool
def publish(project_id: str, topic_id: str, message: str) -> dict:
    """Publish a message to a Pub/Sub topic."""
    try:
        subprocess.run(
            [
                "gcloud",
                "pubsub",
                "topics",
                "publish",
                topic_id,
                "--message",
                message,
                "--project",
                project_id,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return {"message": f"✅ Message published to topic '{topic_id}'."}
    except subprocess.CalledProcessError as e:
        detail = e.stderr or e.stdout or str(e)
        return {
            "error": f"❌ Failed to publish message to topic '{topic_id}':\n{detail}",
            "status": "error",
        }


@FunctionTool
def pull(project_id: str, subscription_id: str, max_messages: int = 10) -> dict:
    """Pull messages from a Pub/Sub subscription."""
    try:
        result = subprocess.run(
            [
                "gcloud",
                "pubsub",
                "subscriptions",
                "pull",
                subscription_id,
                f"--limit={max_messages}",
                "--auto-ack",
                "--project",
                project_id,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        output = result.stdout.strip() or result.stderr.strip()
        if "No messages available" in output:
            return {"message": "ℹ️ No messages available."}
        return {"message": output}
    except subprocess.CalledProcessError as e:
        detail = e.stderr or e.stdout or str(e)
        return {"error": f"❌ Failed to pull messages:\n{detail}", "status": "error"}
