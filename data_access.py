import json
from typing import List, Dict, Any
from config import DATA_DIR, REPORTS_FILE


# =========================================================
# 📂 Generic Loader
# =========================================================
def load_json_file(filename: str) -> List[Dict[str, Any]]:
    """
    Safely load JSON file.
    Returns empty list if file is missing or invalid.
    """
    path = DATA_DIR / filename

    if not path.exists():
        return []

    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return []


# =========================================================
# 📂 Specific Loaders
# =========================================================
def load_users():
    return load_json_file("users.json")


def load_crashes():
    return load_json_file("crashes.json")


def load_changes():
    return load_json_file("changes.json")


def load_cookbook():
    return load_json_file("cookbook.json")


# =========================================================
# 💾 Save Reports
# =========================================================
def save_report(report: Dict[str, Any]):
    """
    Append report to reports.json safely.
    """

    if REPORTS_FILE.exists():
        try:
            with open(REPORTS_FILE) as f:
                data = json.load(f)
        except Exception:
            data = []
    else:
        data = []

    data.append(report)

    with open(REPORTS_FILE, "w") as f:
        json.dump(data, f, indent=2)