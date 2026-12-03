"""
Calibration models for Phase 3: Self-Calibrating Feedback Loop.

Tracks campaign predictions against real-world results and maintains
per-ICP dimension weight adjustments to improve PoA accuracy over time.

No PII stored - aggregate signal only.
"""

from typing import Optional
from pydantic import BaseModel, Field


class CreateCampaignRequest(BaseModel):
    """Link a PoA prediction to a named campaign for later calibration."""

    campaign_id: Optional[str] = Field(
        default=None,
        description="Optional ID - auto-generated (UUID) if not provided"
    )
    icp_id: str = Field(description="ID of the ICP profile used (must match ICPProfile.id)")
    icp_name: str = Field(description="Human-readable name of the ICP (for display)")
    predicted_poa: float = Field(ge=0, le=100, description="PoA score returned by /score")
    dimension_scores: dict[str, float] = Field(
        description="Per-dimension scores from the scoring result (psychographic, environmental, historical, semantic)"
    )
    channel: str = Field(default="email", description="Channel the copy was scored for")


class CampaignRecord(BaseModel):
    """Stored campaign prediction record."""

    campaign_id: str
    icp_id: str
    icp_name: str
    predicted_poa: float
    dimension_scores: dict[str, float]
    channel: str
    created_at: str  # ISO 8601


class IngestResultRequest(BaseModel):
    """Real-world campaign performance data. Aggregate only - no PII."""

    impressions: int = Field(ge=1, description="Total impressions/sends")
    clicks: int = Field(default=0, ge=0, description="Total clicks")
    conversions: int = Field(
        default=0, ge=0,
        description="Total conversions (purchases, signups, meetings booked, etc.)"
    )
    replies: int = Field(
        default=0, ge=0,
        description="Total replies (relevant for email/LinkedIn channels)"
    )
    notes: Optional[str] = Field(
        default=None,
        description="Optional campaign notes - no PII, aggregate context only"
    )


class CampaignResult(BaseModel):
    """Stored real-world result record."""

    campaign_id: str
    impressions: int
    clicks: int
    conversions: int
    replies: int
    notes: Optional[str]
    ingested_at: str  # ISO 8601


class CalibrationGap(BaseModel):
    """Gap analysis between predicted PoA and actual conversion rate."""

    campaign_id: str
    icp_id: str
    icp_name: str
    predicted_poa: float = Field(description="PoA score predicted before campaign launch")
    actual_conversion_rate: float = Field(description="Actual conversion rate (0-100 normalized)")
    gap: float = Field(description="predicted_poa - actual_conversion_rate (positive = over-predicted)")
    gap_label: str = Field(description="'Accurate', 'Over-predicted', or 'Under-predicted'")
    dimension_contributions: dict[str, float] = Field(
        description="Each dimension's weighted contribution to the predicted PoA"
    )


class AccuracyDataPoint(BaseModel):
    """Single calibration history entry."""

    campaign_id: str
    predicted_poa: float
    actual_rate: float
    gap: float
    timestamp: str  # ISO 8601


class ICPCalibrationState(BaseModel):
    """Current calibration state for a specific ICP."""

    icp_id: str
    icp_name: str
    dimension_weights: dict[str, float] = Field(
        description="Current calibrated weights per dimension (sum to 1.0)"
    )
    calibration_count: int = Field(description="Number of campaigns used for calibration")
    accuracy_history: list[AccuracyDataPoint] = Field(
        description="History of prediction vs. actual for each calibrated campaign"
    )
    mean_absolute_error: float = Field(
        description="Mean absolute error across all calibrated campaigns (lower = better)"
    )
    last_updated: str  # ISO 8601


class CalibrationDashboard(BaseModel):
    """Aggregate calibration dashboard data."""

    total_campaigns: int
    calibrated_campaigns: int
    mean_absolute_error: Optional[float] = Field(
        default=None,
        description="Overall MAE across all calibrated campaigns"
    )
    campaign_summaries: list[dict] = Field(
        description="Per-campaign summary with predicted vs. actual"
    )
    icp_calibration_states: list[dict] = Field(
        description="Per-ICP calibration state"
    )
