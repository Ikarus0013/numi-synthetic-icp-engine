"""
Workspace models - shared ICP configs and simulation results.
"""

from typing import Optional
from pydantic import BaseModel, Field
from .icp import ICPProfile
from .scoring import ScoringResponse


class SharedResult(BaseModel):
    """A simulation result saved to the workspace for team visibility."""
    id: str
    name: str = Field(description="Human label for this saved result (e.g. 'Q1 cold email vs VP Marketing')")
    icp_id: Optional[str] = None
    icp_name: str
    channel: str
    content_preview: str = Field(description="First 200 chars of the scored copy")
    poa_score: float
    poa_label: str
    created_at: str
    result: ScoringResponse


class SaveResultRequest(BaseModel):
    name: str
    content: str
    result: ScoringResponse


class WorkspaceSummary(BaseModel):
    shared_icps_count: int
    shared_results_count: int
    recent_results: list[SharedResult]
