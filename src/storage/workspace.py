"""
Workspace storage - shared results across the team.
"""

import uuid
from datetime import datetime, timezone
from .store import load_list, save_list
from ..models.workspace import SharedResult, SaveResultRequest

_RESULTS_FILE = "workspace_results.json"


def list_results() -> list[SharedResult]:
    raw = load_list(_RESULTS_FILE)
    results = []
    for r in raw:
        try:
            results.append(SharedResult(**r))
        except Exception:
            pass
    return sorted(results, key=lambda r: r.created_at, reverse=True)


def get_result(result_id: str) -> SharedResult | None:
    for r in load_list(_RESULTS_FILE):
        if r.get("id") == result_id:
            return SharedResult(**r)
    return None


def save_result(req: SaveResultRequest) -> SharedResult:
    entries = load_list(_RESULTS_FILE)
    new_id = f"res-{uuid.uuid4().hex[:8]}"
    entry = SharedResult(
        id=new_id,
        name=req.name,
        icp_id=req.result.icp_name,
        icp_name=req.result.icp_name,
        channel=req.result.channel,
        content_preview=req.content[:200],
        poa_score=req.result.poa_score,
        poa_label=req.result.poa_label,
        created_at=datetime.now(timezone.utc).isoformat(),
        result=req.result,
    )
    entries.append(entry.model_dump())
    save_list(_RESULTS_FILE, entries)
    return entry


def delete_result(result_id: str) -> bool:
    entries = load_list(_RESULTS_FILE)
    new_entries = [r for r in entries if r.get("id") != result_id]
    if len(new_entries) == len(entries):
        return False
    save_list(_RESULTS_FILE, new_entries)
    return True
