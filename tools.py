from datetime import datetime
from mcp.server.fastmcp import FastMCP

from config import groq_client
from helpers import (
    correlate_changes_with_crashes,
    classify_severity,
    parse_issue_duration_text
)
from data_access import (
    load_users,
    load_crashes,
    load_changes,
    load_cookbook,
    save_report
)

# Initialize MCP
mcp = FastMCP("groq-mcp-server")


# =========================================================
# 🔧 TOOL: Get Users
# =========================================================
@mcp.tool()
async def get_users(active_only: bool = False):
    """
    Retrieve user details from the VDI system.

    Use this tool when:
    - You need user metadata (name, system_id, session_id)
    - You want to identify the user’s active session

    Args:
        active_only: If True, return only currently active users

    Returns:
        List of users with system and session information
    """
    users = load_users()

    if active_only:
        users = [u for u in users if u.get("active")]

    return users


# =========================================================
# 🔧 TOOL: Get Crashes
# =========================================================
@mcp.tool()
async def get_crashes(severity: str | None = None):
    """
    Retrieve crash logs from the VDI environment.

    Use this tool when:
    - Investigating user-reported issues
    - Checking for application or session failures
    - Analyzing system stability

    Args:
        severity: Optional filter (low, medium, high, critical)

    Returns:
        List of crash records including latency, error codes, and session state
    """
    crashes = load_crashes()

    if severity:
        crashes = [c for c in crashes if c.get("severity") == severity]

    return crashes


# =========================================================
# 🔧 TOOL: Get Changes
# =========================================================
@mcp.tool()
async def get_changes(crash_id: str | None = None):
    """
    Retrieve system changes related to crashes.

    Use this tool when:
    - Performing root cause analysis (RCA)
    - Checking if a fix was attempted
    - Understanding system modifications

    Args:
        crash_id: Optional filter to get changes linked to a specific crash

    Returns:
        List of changes including description, root cause, and timestamps
    """
    changes = load_changes()

    if crash_id:
        changes = [c for c in changes if c.get("crash_id") == crash_id]

    return changes


# =========================================================
# 🔧 TOOL: Get Cookbook
# =========================================================
@mcp.tool()
async def get_recipes(name: str | None = None):
    """
    Retrieve troubleshooting steps from the cookbook.

    Use this tool when:
    - Providing user-facing instructions
    - Guiding engineers on issue resolution
    - Mapping error codes to fixes

    Args:
        name: Optional search by recipe title

    Returns:
        List of recipes with user instructions and engineer runbooks
    """
    recipes = load_cookbook()

    if name:
        name = name.lower()
        recipes = [r for r in recipes if name in r.get("title", "").lower()]

    return recipes


# =========================================================
# 🔧 TOOL: Parse Duration
# =========================================================
@mcp.tool()
async def parse_issue_duration(user_input: str):
    """
    Extract how long the user has been experiencing an issue.

    Use this tool when:
    - A user describes duration in natural language
    - You need to estimate issue start time
    - Feeding duration into severity or RCA logic

    Examples:
        "since 2 hours"
        "from yesterday"
        "last 30 minutes"

    Args:
        user_input: Raw user query or issue description

    Returns:
        Structured duration data including estimated start time
    """
    return parse_issue_duration_text(user_input)


# =========================================================
# 🔧 TOOL: AI Root Cause Analysis
# =========================================================
@mcp.tool()
async def ai_root_cause_analysis(user_id: str, issue: str):
    """
    Perform AI-powered root cause analysis using Groq LLM.

    Use this tool when:
    - Diagnosing complex issues
    - Correlating crashes with system changes
    - Identifying failure patterns

    This tool analyzes:
    - Crash telemetry
    - Change history
    - Timing relationships
    - Issue duration

    Args:
        user_id: ID of the affected user
        issue: Description of the problem

    Returns:
        Structured RCA including root cause, confidence, observations, and fixes
    """

    users = load_users()
    crashes = load_crashes()
    changes = load_changes()

    user = next((u for u in users if u["id"] == user_id), None)
    if not user:
        return {"error": "User not found"}

    user_crashes = [c for c in crashes if c["user_id"] == user_id]

    correlated_data = correlate_changes_with_crashes(user_crashes, changes)

    duration_data = parse_issue_duration_text(issue)

    prompt = f"""
You are a senior Citrix VDI SRE.

Perform ROOT CAUSE ANALYSIS using:
- Crash telemetry
- Change history
- Timing correlation

USER:
Name: {user['name']}
System: {user['system_id']}
Session: {user['session_id']}

ISSUE:
{issue}

DURATION:
{duration_data}

CORRELATED DATA:
{correlated_data}

RULES:
1. Change after crash → fix attempt
2. Crash after change → failed fix
3. Change before crash → possible cause

OUTPUT JSON ONLY:
{{
  "root_cause": "...",
  "confidence": "low/medium/high",
  "change_impact": "...",
  "failure_pattern": "...",
  "key_observations": ["..."],
  "recommended_fix": ["..."]
}}
"""

    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2
    )

    try:
        import json
        return json.loads(response.choices[0].message.content)
    except Exception:
        return {"raw_output": response.choices[0].message.content}


# =========================================================
# 🔧 TOOL: Generate Engineer Report
# =========================================================
@mcp.tool()
async def generate_engineer_report(user_id: str, issue: str):
    """
    Generate a complete incident report and escalate to engineering.

    Use this tool when:
    - A user reports an issue
    - You need to create a structured incident record
    - Escalation to engineering is required

    This tool performs:
    - User lookup
    - Crash analysis
    - Severity classification
    - AI root cause analysis
    - Cookbook mapping
    - Report storage

    Args:
        user_id: ID of the affected user
        issue: Description of the problem

    Returns:
        - Severity level
        - User-facing troubleshooting steps
        - Confirmation of escalation
    """

    users = load_users()
    crashes = load_crashes()
    recipes = load_cookbook()

    user = next((u for u in users if u["id"] == user_id), None)
    if not user:
        return {"error": "User not found"}

    user_crashes = [c for c in crashes if c["user_id"] == user_id]

    duration_data = parse_issue_duration_text(issue)

    severity = classify_severity(user_crashes, duration_data)

    rca = await ai_root_cause_analysis(user_id, issue)

    # Match cookbook
    matched = []
    for crash in user_crashes:
        for r in recipes:
            if crash["error_code"] in r.get("related_error_codes", []):
                matched.append(r)

    # Deduplicate
    matched = {r["id"]: r for r in matched}.values()

    report = {
        "report_id": f"report_{int(datetime.utcnow().timestamp())}",
        "generated_at": datetime.utcnow().isoformat(),
        "severity": severity,
        "user_details": user,
        "issue_summary": issue,
        "duration": duration_data,
        "crash_details": user_crashes,
        "root_cause_analysis": rca,
        "engineer_actions": [
            {
                "issue": r["title"],
                "steps": r["engineer_runbook"]
            }
            for r in matched
        ]
    }

    save_report(report)

    return {
        "message": "Issue recorded and escalated.",
        "severity": severity,
        "user_instructions": [
            {
                "issue": r["title"],
                "steps": r["user_instructions"]
            }
            for r in matched
        ]
    }