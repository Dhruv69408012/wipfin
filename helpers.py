import re
from datetime import datetime, timedelta


# =========================================================
# 🔁 Correlate Changes with Crashes
# =========================================================
def correlate_changes_with_crashes(crashes, changes):
    """
    Map changes to crashes with timing relationship.
    """

    correlated = []

    for crash in crashes:
        crash_time = datetime.fromisoformat(crash["timestamp"].replace("Z", ""))

        related = []

        for change in changes:
            if change["crash_id"] == crash["id"]:
                change_time = datetime.fromisoformat(change["timestamp"].replace("Z", ""))

                relation = "after_crash" if change_time > crash_time else "before_crash"

                related.append({
                    "change_id": change["id"],
                    "description": change["description"],
                    "root_cause": change.get("root_cause"),
                    "relation": relation,
                    "time_diff_minutes": abs((change_time - crash_time).total_seconds()) / 60
                })

        correlated.append({
            "crash_id": crash["id"],
            "application": crash.get("application"),
            "error_code": crash.get("error_code"),
            "latency": crash.get("latency_ms"),
            "session_state": crash.get("session_state"),
            "changes": related
        })

    return correlated


# =========================================================
# ⚠️ Severity Classification
# =========================================================
def classify_severity(crashes, duration_data=None):
    """
    Auto-classify severity based on crashes + duration.
    """

    if not crashes:
        return "low"

    max_latency = max(c.get("latency_ms", 0) for c in crashes)
    has_critical = any(c["severity"] == "critical" for c in crashes)
    has_high = any(c["severity"] == "high" for c in crashes)

    session_states = [c.get("session_state", "") for c in crashes]

    long_duration = False
    if duration_data and duration_data.get("detected"):
        duration_text = duration_data.get("duration", "")
        if "hours" in duration_text or "days" in duration_text:
            long_duration = True

    if has_critical or max_latency > 800:
        return "critical"
    if has_high or max_latency > 400 or "Frozen" in session_states:
        return "high"
    if long_duration:
        return "medium"

    return "low"


# =========================================================
# ⏱ Parse Issue Duration
# =========================================================
def parse_issue_duration_text(user_input: str):
    """
    Extract how long the user has been experiencing an issue.
    (Pure function version — no MCP)
    """

    now = datetime.utcnow()
    text = user_input.lower()

    patterns = [
        (r"(\d+)\s*minutes?", "minutes"),
        (r"(\d+)\s*hours?", "hours"),
        (r"(\d+)\s*days?", "days"),
    ]

    for pattern, unit in patterns:
        match = re.search(pattern, text)
        if match:
            value = int(match.group(1))

            if unit == "minutes":
                start_time = now - timedelta(minutes=value)
            elif unit == "hours":
                start_time = now - timedelta(hours=value)
            elif unit == "days":
                start_time = now - timedelta(days=value)

            return {
                "detected": True,
                "duration": f"{value} {unit}",
                "estimated_start_time": start_time.isoformat()
            }

    if "yesterday" in text:
        start_time = now - timedelta(days=1)
        return {
            "detected": True,
            "duration": "1 day",
            "estimated_start_time": start_time.isoformat()
        }

    return {
        "detected": False,
        "message": "Could not determine issue duration"
    }