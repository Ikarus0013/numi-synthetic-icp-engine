"""
Experiment backlog storage.

experiment_backlog.json — list of suggestion records:
{
  "id": "uuid",
  "hypothesis": "...",
  "content_type": "linkedin_post",
  "channel": "linkedin",
  "funnel_stage": "awareness | consideration | conversion",
  "target_emotion": "fear | aspiration | curiosity | ...",
  "projected_impact": "high | medium | low",
  "rationale": "...",
  "based_on": "...",
  "status": "suggested | dismissed | in_progress | done",
  "created_at": "ISO",
  "updated_at": "ISO"
}
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_FILE = "experiment_backlog.json"


def _path() -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / _FILE


def _load() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    try:
        with open(p) as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def _save(records: list[dict]) -> None:
    with open(_path(), "w") as f:
        json.dump(records, f, indent=2)


def list_experiments(status: str | None = None) -> list[dict]:
    records = _load()
    if status:
        records = [r for r in records if r.get("status") == status]
    # Sort: pinned first, then by projected_impact, then by created_at
    impact_order = {"high": 0, "medium": 1, "low": 2}
    records.sort(key=lambda r: (
        0 if r.get("pinned") else 1,
        impact_order.get(r.get("projected_impact", "low"), 2),
        r.get("created_at", ""),
    ))
    return records


def save_experiments(suggestions: list[dict]) -> list[dict]:
    """Replace current suggested experiments (status=suggested) with new batch."""
    existing = _load()
    # Keep non-suggested records (dismissed, in_progress, done)
    keep = [r for r in existing if r.get("status") != "suggested"]
    now = datetime.now(timezone.utc).isoformat()
    new_records = []
    for s in suggestions:
        new_records.append({
            "id": str(uuid.uuid4()),
            "hypothesis": s.get("hypothesis", ""),
            "content_type": s.get("content_type", ""),
            "channel": s.get("channel", ""),
            "funnel_stage": s.get("funnel_stage", ""),
            "target_emotion": s.get("target_emotion", ""),
            "projected_impact": s.get("projected_impact", "medium"),
            "rationale": s.get("rationale", ""),
            "based_on": s.get("based_on", ""),
            "status": "suggested",
            "pinned": False,
            "created_at": now,
            "updated_at": now,
        })
    all_records = keep + new_records
    _save(all_records)
    return all_records


def update_experiment(exp_id: str, updates: dict) -> dict | None:
    records = _load()
    for i, r in enumerate(records):
        if r.get("id") == exp_id:
            records[i] = {**r, **updates, "updated_at": datetime.now(timezone.utc).isoformat()}
            _save(records)
            return records[i]
    return None
