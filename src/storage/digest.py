"""
Digest storage — persists the latest generated digest and email settings.

digest.json schema:
  week_of              — ISO date string (Monday of the week)
  goal_progress        — dict
  channel_activity     — dict
  top_performer        — dict | None
  worst_performer      — dict | None
  accuracy_update      — dict
  experiment_backlog_preview — list[dict]
  suggested_focus      — str
  narrative_markdown   — str
  generated_at         — ISO datetime string
  reviewed_at          — ISO datetime string | None

settings.json schema:
  email        — str | None
  send_friday  — bool (default True)
  send_hour    — int 17 (5pm)
"""

import json
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_DIGEST_FILE = "digest.json"
_DIGEST_SETTINGS_FILE = "digest_settings.json"


def _path(filename: str) -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / filename


# ── Digest ────────────────────────────────────────────────────────────────────

def load_digest() -> dict | None:
    p = _path(_DIGEST_FILE)
    if not p.exists():
        return None
    try:
        with open(p) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def save_digest(digest: dict) -> dict:
    with open(_path(_DIGEST_FILE), "w") as f:
        json.dump(digest, f, indent=2)
    return digest


def mark_reviewed(ts: str) -> dict | None:
    digest = load_digest()
    if digest is None:
        return None
    digest["reviewed_at"] = ts
    return save_digest(digest)


# ── Settings ──────────────────────────────────────────────────────────────────

def load_settings() -> dict:
    p = _path(_DIGEST_SETTINGS_FILE)
    if not p.exists():
        return {"email": None, "send_friday": True, "send_hour": 17}
    try:
        with open(p) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {"email": None, "send_friday": True, "send_hour": 17}


def save_settings(settings: dict) -> dict:
    with open(_path(_DIGEST_SETTINGS_FILE), "w") as f:
        json.dump(settings, f, indent=2)
    return settings
