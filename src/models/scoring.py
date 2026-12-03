"""
Request/response models for the PoA scoring API.
"""

from typing import Optional
from pydantic import BaseModel, Field
from .icp import ICPProfile


class ScoringRequest(BaseModel):
    """Input to the PoA scoring engine."""

    content: str = Field(
        description="The marketing copy to evaluate (email, ad, LinkedIn message, landing page, etc.)"
    )
    icp: ICPProfile = Field(
        description="The Ideal Customer Profile to simulate against"
    )
    channel: Optional[str] = Field(
        default="email",
        description="Channel context: 'email', 'linkedin', 'paid_ad', 'landing_page', 'sms', 'cold_call_script'"
    )
    context: Optional[str] = Field(
        default=None,
        description="Optional additional context (e.g. campaign goal, offer details, competitive context)"
    )


class DimensionScore(BaseModel):
    """Score and explanation for a single ICP dimension."""

    score: float = Field(
        description="Score from 0-100 for this dimension",
        ge=0,
        le=100,
    )
    explanation: str = Field(
        description="Plain-language explanation of why this score was assigned"
    )
    strengths: list[str] = Field(
        default_factory=list,
        description="Specific elements of the copy that resonated with this dimension"
    )
    gaps: list[str] = Field(
        default_factory=list,
        description="Specific elements that missed or misaligned with this dimension"
    )
    suggestions: list[str] = Field(
        default_factory=list,
        description="Concrete suggestions to improve score on this dimension"
    )


class ScoringResponse(BaseModel):
    """Full PoA scoring result with per-dimension breakdown."""

    poa_score: float = Field(
        description="Overall Probability of Action score, 0-100%",
        ge=0,
        le=100,
    )
    poa_label: str = Field(
        description="Human-readable label: 'Very Low', 'Low', 'Moderate', 'High', 'Very High'"
    )
    dimensions: dict[str, DimensionScore] = Field(
        description="Per-dimension scores: psychographic, environmental, historical, semantic"
    )
    overall_explanation: str = Field(
        description="Plain-language summary of the overall PoA assessment"
    )
    top_strengths: list[str] = Field(
        default_factory=list,
        description="Top 3 things the copy does well against this ICP"
    )
    top_improvements: list[str] = Field(
        default_factory=list,
        description="Top 3 highest-leverage improvements"
    )
    icp_name: str = Field(description="Name of the ICP that was scored against")
    channel: str = Field(description="Channel the copy was evaluated for")
    history_record_id: str | None = Field(default=None, description="ID of the auto-saved history record")


class RewriteSuggestion(BaseModel):
    """A single rewrite suggestion with its score."""

    content: str = Field(description="The rewritten marketing copy")
    score: float = Field(description="PoA score for this rewrite, 0-100", ge=0, le=100)
    dimension_scores: dict[str, float] = Field(description="Per-dimension scores for this rewrite")
    delta: float = Field(description="Score delta vs. original (positive = improvement)")
    rationale: str = Field(description="One-line explanation of what was changed and why")


class RewriteRequest(BaseModel):
    """Request to generate rewrite suggestions for marketing copy."""

    content: str = Field(description="The original marketing copy to improve")
    icp: ICPProfile = Field(description="The ICP profile to score against")
    channel: Optional[str] = Field(default="email", description="Channel context")
    context: Optional[str] = Field(default=None, description="Optional campaign context")
    original_score: float = Field(description="The original PoA score (0-100)")
    original_dimension_scores: dict[str, float] = Field(
        description="Per-dimension scores from the original scoring"
    )


class RewriteResponse(BaseModel):
    """Rewrite suggestions with pre-scored alternatives."""

    rewrites: list[RewriteSuggestion] = Field(description="Scored rewrite alternatives")
    target_dimension: str = Field(description="The weakest dimension that rewrites focus on")
    all_lower: bool = Field(
        default=False,
        description="True if all rewrites scored lower than original (A/B testing variants)"
    )


class PersonaGenerationRequest(BaseModel):
    """Request to generate a synthetic ICP persona from seed attributes."""

    seed_description: str = Field(
        description="A brief description of the target persona (e.g. 'VP Engineering at a fintech startup, 2 years post-Series A, under pressure to ship faster')"
    )
    industry: Optional[str] = Field(default=None, description="Industry/vertical to anchor the persona")
    role: Optional[str] = Field(default=None, description="Job title or function")
    company_stage: Optional[str] = Field(
        default=None,
        description="Company stage (e.g. 'bootstrapped', 'seed', 'Series A', 'Series B', 'enterprise')"
    )
    persona_name: Optional[str] = Field(
        default=None,
        description="Optional name for the generated persona. Auto-generated if not provided."
    )
