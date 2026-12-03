"""
Persistent store for the content plan (scheduling queue).

Schema per item:
{
  id: str (UUID),
  content: str,
  channel: str,
  score: float | None,
  status: "draft" | "approved" | "scheduled" | "published" | "failed",
  scheduled_at: str | None (ISO8601),
  published_at: str | None (ISO8601),
  linkedin_urn: str | None,
  linkedin_url: str | None,
  history_record_id: str | None,
  notes: str | None,
  created_at: str,
  updated_at: str,
  retry_count: int,
}
"""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_PLAN_FILE = "content_plan.json"


def _path() -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / _PLAN_FILE


def _load() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    try:
        with open(p) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return []


def _save(items: list[dict]) -> None:
    with open(_path(), "w") as f:
        json.dump(items, f, indent=2)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_plan_item(
    content: str,
    channel: str,
    score: float | None = None,
    scheduled_at: str | None = None,
    history_record_id: str | None = None,
    notes: str | None = None,
) -> dict:
    item = {
        "id": str(uuid.uuid4()),
        "content": content,
        "channel": channel,
        "score": score,
        "status": "draft",
        "scheduled_at": scheduled_at,
        "published_at": None,
        "linkedin_urn": None,
        "linkedin_url": None,
        "history_record_id": history_record_id,
        "notes": notes,
        "created_at": _now(),
        "updated_at": _now(),
        "retry_count": 0,
    }
    items = _load()
    items.insert(0, item)
    _save(items)
    return item


def list_plan(status: str | None = None) -> list[dict]:
    items = _load()
    if status:
        items = [i for i in items if i.get("status") == status]
    items.sort(key=lambda x: x.get("scheduled_at") or x.get("created_at") or "")
    return items


def get_plan_item(item_id: str) -> dict | None:
    for item in _load():
        if item.get("id") == item_id:
            return item
    return None


def update_plan_item(item_id: str, updates: dict) -> dict | None:
    items = _load()
    for item in items:
        if item.get("id") == item_id:
            item.update(updates)
            item["updated_at"] = _now()
            _save(items)
            return item
    return None


def delete_plan_item(item_id: str) -> bool:
    items = _load()
    new_items = [i for i in items if i.get("id") != item_id]
    if len(new_items) == len(items):
        return False
    _save(new_items)
    return True


def get_due_items() -> list[dict]:
    """Return approved items whose scheduled_at is in the past."""
    now = _now()
    return [
        i for i in _load()
        if i.get("status") == "approved"
        and i.get("scheduled_at")
        and i["scheduled_at"] <= now
    ]
