import json, os, subprocess, tempfile
from typing import Dict, List
from google.adk.tools import FunctionTool


def _gcloud(cmd: List[str]) -> str:
    """Helper function to execute gcloud commands."""
    return subprocess.check_output(cmd, text=True, stderr=subprocess.STDOUT)

@FunctionTool
def create_dashboard(
    project_id: str,
    dashboard_display_name: str,
    service_name: str = "dorm-lost-and-found",
    region: str = "us-central1",
) -> Dict[str, str]:
    """Create a monitoring dashboard (latency chart for a named service).

    The dashboard JSON structure has been updated to align with the Google Cloud
    Monitoring API's expected format, using 'gridLayout' and 'widgets'.
    """
    dashboard_json = {
        "displayName": dashboard_display_name,
        "gridLayout": { # Changed from "charts" to "gridLayout"
            "columns": 1, # Define a single-column layout for simplicity
            "widgets": [{ # Charts are now defined as "widgets" within the layout
                "title": "95 % latency",
                "xyChart": {
                    "dataSets": [{
                        "timeSeriesQuery": {
                            "timeSeriesFilter": {
                                "filter": (
                                    'metric.type="run.googleapis.com/request_latencies" '
                                    f'resource.label."service_name"="{service_name}" '
                                    f'resource.label."location"="{region}"'
                                ),
                                "aggregation": {
                                    "alignmentPeriod": "300s",
                                    "perSeriesAligner": "ALIGN_PERCENTILE_95"
                                }
                            }
                        }
                    }]
                }
            }]
        }
    }

    # On Windows the temp file must be closed before gcloud can read it.
    path = None
    try:
        handle = tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False)
        path = handle.name
        json.dump(dashboard_json, handle)
        handle.flush()
        handle.close()
        name = _gcloud([
            "gcloud", "monitoring", "dashboards", "create",
            f"--project={project_id}",
            f"--config-from-file={path}",
            "--format=value(name)",
        ]).strip()
        return {
            "status": "success",
            "message": f"✅ Dashboard created: {name}",
            "dashboard_name": name,
        }
    except subprocess.CalledProcessError as e:
        detail = (e.output or str(e)).strip()
        return {
            "status": "error",
            "error_message": detail,
            "message": f"❌ {detail}",
        }
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


@FunctionTool
def create_alert(
    project_id: str,
    alert_display_name: str,
    metric_type: str,
    threshold_value: float,
    comparison: str = "COMPARISON_GT",
    duration_sec: int = 300,
) -> Dict[str, str]:
    """Create a simple threshold alerting policy."""
    policy = {
        "displayName": alert_display_name,
        "combiner": "AND",
        "conditions": [{
            "displayName": "threshold-condition",
            "conditionThreshold": {
                "filter": f'metric.type="{metric_type}"',
                "comparison": comparison,
                "thresholdValue": threshold_value,
                "duration": f"{duration_sec}s"
            }
        }]
    }

    path = None
    try:
        handle = tempfile.NamedTemporaryFile("w+", suffix=".json", delete=False)
        path = handle.name
        json.dump(policy, handle)
        handle.flush()
        handle.close()
        name = _gcloud([
            "gcloud", "alpha", "monitoring", "policies", "create",
            f"--project={project_id}",
            f"--policy-from-file={path}",
            "--format=value(name)",
        ]).strip()
        return {"status": "success", "alert_policy_name": name}
    except subprocess.CalledProcessError as e:
        return {"status": "error", "error_message": e.output.strip()}
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

def get_tools():
    """Return the FunctionTools this module exports."""
    return [create_dashboard, create_alert]
