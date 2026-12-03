"""
Simple JSON file store for Numi calibration data.

All data is aggregate only - no PII stored.
"""

import json
from pathlib import Path

DATA_DIR = Path(__file__).parent.parent.parent / "data"


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(exist_ok=True)


def load_list(filename: str) -> list:
    """Load a JSON list from disk. Returns [] if file doesn't exist."""
    _ensure_data_dir()
    path = DATA_DIR / filename
    if not path.exists():
        return []
    with open(path) as f:
        return json.load(f)


def save_list(filename: str, data: list) -> None:
    """Save a JSON list to disk."""
    _ensure_data_dir()
    with open(DATA_DIR / filename, "w") as f:
        json.dump(data, f, indent=2)
