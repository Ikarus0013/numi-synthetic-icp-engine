"""
Channel-level calibrated dimension weights.

Schema (channel_weights.json):
{
  "linkedin": {
    "weights": { "psychographic": 0.38, "environmental": 0.22, ... },
    "records_used": 14,
    "updated_at": "2026-04-21T...",
    "history": [
      {
        "updated_at": "...",
        "records_used": 7,
        "weights": { ... },
        "prev_weights": { ... }
      }
    ]
  }
}
"""

import json
from pathlib import Path

_DATA_DIR = Path(__file__).parent.parent.parent / "data"
_FILE = "channel_weights.json"


def _path() -> Path:
    _DATA_DIR.mkdir(exist_ok=True)
    return _DATA_DIR / _FILE


def load_all() -> dict:
    p = _path()
    if not p.exists():
        return {}
    try:
        with open(p) as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def load_channel(channel: str) -> dict | None:
    return load_all().get(channel)


def save_channel(channel: str, entry: dict) -> None:
    all_weights = load_all()
    all_weights[channel] = entry
    with open(_path(), "w") as f:
        json.dump(all_weights, f, indent=2)


def get_weights(channel: str) -> dict[str, float] | None:
    entry = load_channel(channel)
    if entry:
        return entry.get("weights")
    return None
