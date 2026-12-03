"""
Persistent user ICP storage.

Saves and loads the user's primary ICP profile to/from data/icp_profile.json.
"""

import json
from pathlib import Path
from ..models.icp import ICPProfile

DATA_DIR = Path(__file__).parent.parent.parent / "data"
ICP_FILE = DATA_DIR / "icp_profile.json"


def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(exist_ok=True)


def load_icp() -> ICPProfile | None:
    """Load the saved user ICP. Returns None if no ICP has been saved yet."""
    _ensure_data_dir()
    if not ICP_FILE.exists():
        return None
    with open(ICP_FILE) as f:
        data = json.load(f)
    return ICPProfile(**data)


def save_icp(profile: ICPProfile) -> ICPProfile:
    """Save the user ICP profile to disk. Returns the saved profile."""
    _ensure_data_dir()
    with open(ICP_FILE, "w") as f:
        json.dump(profile.model_dump(), f, indent=2)
    return profile
