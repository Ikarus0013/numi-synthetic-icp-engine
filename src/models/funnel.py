"""
Models for multi-touch funnel simulation.

A funnel simulation scores a sequence of marketing touches (e.g. cold email →
follow-up email → LinkedIn DM → retargeting ad) against a single ICP, tracking
cumulative engagement probability and simulated drop-off at each step.
"""

from typing import Optional
from pydantic import BaseModel, Field
from .icp import ICPProfile
from .scoring import ScoringResponse


class FunnelTouch(BaseModel):
    """A single touch (message + channel) in a multi-step funnel."""
    step: int = Field(description="Step number, starting at 1")
    channel: str = Field(description="Channel: 'email', 'linkedin', 'paid_ad', 'landing_page', 'sms', 'cold_call_script'")
    content: str = Field(description="The marketing copy for this touch")
    label: Optional[str] = Field(default=None, description="Optional label (e.g. 'Day 1 cold email', 'Day 5 follow-up')")
    context: Optional[str] = Field(default=None, description="Optional context for this specific touch")
    funnel_stage: Optional[str] = Field(default=None, description="awareness | consideration | decision | retention")


class FunnelSimulationRequest(BaseModel):
    """Request to simulate a multi-touch outbound funnel against an ICP."""
    touches: list[FunnelTouch] = Field(
        description="Ordered sequence of marketing touches (2-10 recommended)",
        min_length=1,
        max_length=10,
    )
    icp: ICPProfile = Field(description="The ICP to simulate the full sequence against")
    funnel_goal: Optional[str] = Field(
        default=None,
        description="The desired outcome of this funnel (e.g. 'Book a demo', 'Free trial signup', 'Reply to DM')"
    )


class TouchResult(BaseModel):
    """Simulation result for a single funnel touch."""
    step: int
    channel: str
    label: Optional[str]
    poa_score: float = Field(description="PoA score for this touch, 0-100")
    poa_label: str
    engagement_probability: float = Field(
        description="Estimated probability (0-1) the ICP engages with THIS touch given prior sequence context"
    )
    cumulative_conversion_probability: float = Field(
        description="Estimated probability (0-1) the ICP converts by this step (cumulative)"
    )
    dimension_scores: dict[str, float] = Field(description="Raw dimension scores for this touch")
    fatigue_penalty: float = Field(
        default=0.0,
        description="Score reduction applied due to sequence fatigue (0-1 scale, 0 = no penalty)"
    )
    key_insight: str = Field(description="Single most actionable insight about this touch in this sequence position")
    scoring_detail: ScoringResponse


class FunnelSimulationResponse(BaseModel):
    """Full funnel simulation result with per-touch breakdown and sequence-level insights."""
    icp_name: str
    funnel_goal: Optional[str]
    total_touches: int
    overall_funnel_score: float = Field(
        description="Weighted average PoA across the sequence, penalized for fatigue and consistency gaps"
    )
    overall_funnel_label: str
    projected_conversion_rate: float = Field(
        description="Estimated end-of-funnel conversion probability (0-100 as percentage)"
    )
    touches: list[TouchResult]
    sequence_strengths: list[str] = Field(description="What the sequence does well as a whole")
    sequence_gaps: list[str] = Field(description="Weaknesses in the sequence logic or progression")
    sequence_recommendations: list[str] = Field(description="Highest-leverage changes to the full sequence")
    best_touch: int = Field(description="Step number of the highest-scoring touch")
    weakest_touch: int = Field(description="Step number of the lowest-scoring touch")
    coherence_score: Optional[float] = Field(default=None, description="Sequence coherence score 0-100")
    coherence_dimensions: Optional[dict] = Field(default=None, description="Coherence sub-scores: narrative_consistency, commitment_escalation, tone_coherence, message_fatigue_risk, gap_risk")
    weakest_link_explanation: Optional[str] = Field(default=None, description="Why the weakest touch is the limiting factor and how to fix it")
