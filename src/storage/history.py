"""
Server-side score history storage.

Schema per record:
  id             — uuid
  timestamp      — ISO8601 string
  channel        — e.g. 'linkedin', 'cold_email'
  content_snippet — first 150 chars of content
  full_content   — complete content string
  icp_snapshot   — dict snapshot of ICPProfile used
  score          — overall PoA score (float)
  dimension_scores — dict[str, float] per-dimension scores
  verdict        — overall_explanation string from scorer
  rewrites_generated — bool (always False at score time)
  published      — bool (always False at score time)
  outcome        — None until M08 fills it
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_HISTORY_FILE = "history.json"


def _path() -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / _HISTORY_FILE


def _load_raw() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    try:
        with open(p) as f:
            data = json.load(f)
        if not isinstance(data, list):
            return []
        return data
    except (json.JSONDecodeError, OSError):
        # Corrupted file — start fresh, don't crash
        return []


def _save_raw(records: list[dict]) -> None:
    with open(_path(), "w") as f:
        json.dump(records, f, indent=2)


def save_history_record(
    *,
    channel: str,
    full_content: str,
    icp_snapshot: dict,
    score: float,
    dimension_scores: dict[str, float],
    verdict: str,
) -> dict:
    """Append one scored result to history.json and return the saved record."""
    record = {
        "id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "channel": channel,
        "content_snippet": full_content[:150],
        "full_content": full_content,
        "icp_snapshot": icp_snapshot,
        "score": round(score, 1),
        "dimension_scores": {k: round(v, 1) for k, v in dimension_scores.items()},
        "verdict": verdict,
        "rewrites_generated": False,
        "published": False,
        "outcome": None,
    }
    records = _load_raw()
    records.insert(0, record)
    _save_raw(records)
    return record


def list_history(
    channel: str | None = None,
    has_outcomes: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """
    Return (page, total_count) of history records sorted newest-first.

    Args:
        channel:      optional filter, e.g. 'linkedin'
        has_outcomes: optional filter — True: only records with outcome, False: only without
        limit:        page size (default 20)
        offset:       pagination offset (default 0)
    """
    records = _load_raw()
    if channel:
        records = [r for r in records if r.get("channel") == channel]
    if has_outcomes is True:
        records = [r for r in records if r.get("outcome") is not None]
    elif has_outcomes is False:
        records = [r for r in records if r.get("outcome") is None]
    total = len(records)
    page = records[offset: offset + limit]
    return page, total


def get_history_record(record_id: str) -> dict | None:
    """Get a single history record by id."""
    for r in _load_raw():
        if r.get("id") == record_id:
            return r
    return None


def update_history_record(record_id: str, updates: dict) -> dict | None:
    """Patch fields on a history record. Returns updated record or None if not found."""
    records = _load_raw()
    for i, r in enumerate(records):
        if r.get("id") == record_id:
            records[i] = {**r, **updates}
            _save_raw(records)
            return records[i]
    return None
