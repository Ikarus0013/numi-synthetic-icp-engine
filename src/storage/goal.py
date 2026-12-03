"""
GTM Goal persistent store.

Schema:
  metric         — 'leads' | 'impressions' | 'replies' | 'conversions' | 'pipeline_value'
  target_number  — int
  timeline_days  — int
  timeline_start_date — ISO date string
  primary_channel — channel key e.g. 'linkedin', 'cold_email'
  secondary_channels — list[str]
  current_progress — int (manually updated or auto-incremented)
  notes          — str (optional)
  archived       — bool (True once goal is marked complete)
"""

import json
from datetime import datetime, timezone
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_GOAL_FILE = "goal.json"


def _path() -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / _GOAL_FILE


def load_goal() -> dict | None:
    """Load the current active goal. Returns None if not set."""
    p = _path()
    if not p.exists():
        return None
    try:
        with open(p) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def save_goal(goal: dict) -> dict:
    """Save/update goal. Returns the saved goal."""
    with open(_path(), "w") as f:
        json.dump(goal, f, indent=2)
    return goal


def days_remaining(goal: dict) -> int:
    """Calculate days remaining from timeline_start_date + timeline_days."""
    try:
        start = datetime.fromisoformat(goal["timeline_start_date"])
        end = start.replace(tzinfo=None) if start.tzinfo else start
        now = datetime.now()
        elapsed = (now - end).days
        return max(0, goal["timeline_days"] - elapsed)
    except (KeyError, ValueError):
        return goal.get("timeline_days", 30)
