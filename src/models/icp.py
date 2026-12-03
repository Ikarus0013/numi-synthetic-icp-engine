"""
ICP (Ideal Customer Profile) schema definitions.

Each ICP is modeled across four dimensions that collectively describe
how a target persona thinks, feels, operates, and communicates.
"""

from typing import Optional
from pydantic import BaseModel, Field


class PsychographicDimension(BaseModel):
    """
    Inner-world model: what drives and scares this person.

    These are the psychological levers that determine whether someone
    feels a message is *about them* vs. generic noise.
    """

    # Core motivators
    primary_ambitions: list[str] = Field(
        description="Top goals or aspirations (e.g. 'grow revenue 3x', 'get promoted', 'build a lasting brand')"
    )
    core_fears: list[str] = Field(
        description="Deepest professional/personal fears (e.g. 'being left behind by AI', 'losing the team's trust', 'missing quota')"
    )
    identity_statements: list[str] = Field(
        default_factory=list,
        description="How they see themselves (e.g. 'I'm a builder', 'I'm data-driven', 'I care about my team')"
    )
    values: list[str] = Field(
        default_factory=list,
        description="Core values that guide decisions (e.g. 'efficiency', 'authenticity', 'innovation')"
    )
    pain_points: list[str] = Field(
        default_factory=list,
        description="Active frustrations they want solved right now"
    )


class EnvironmentalDimension(BaseModel):
    """
    Context model: what is happening around this person right now.

    High environmental load means they are overwhelmed and need
    immediate clarity. Low load means they have space to explore.
    """

    load_level: str = Field(
        description="Current cognitive/operational load: 'low', 'medium', 'high', 'overwhelmed'"
    )
    decision_cycle: str = Field(
        description="Where they are in their buying/decision process: 'unaware', 'problem-aware', 'solution-aware', 'vendor-evaluating', 'ready-to-buy'"
    )
    team_size: Optional[str] = Field(
        default=None,
        description="Team or company size context (e.g. 'solo', '2-10', '11-50', '51-200', '200+')"
    )
    industry: Optional[str] = Field(
        default=None,
        description="Industry or vertical (e.g. 'B2B SaaS', 'e-commerce', 'fintech', 'agency')"
    )
    role: Optional[str] = Field(
        default=None,
        description="Job title / function (e.g. 'VP of Marketing', 'Founder', 'Head of Growth')"
    )
    current_pressures: list[str] = Field(
        default_factory=list,
        description="Active business pressures shaping decisions (e.g. 'board wants 40% growth', 'competitor just launched', 'team is understaffed')"
    )


class HistoricalDimension(BaseModel):
    """
    Memory model: what has this person been exposed to before.

    Prior exposure shapes skepticism, familiarity, and the bar needed
    to break through existing mental models.
    """

    solution_awareness: str = Field(
        description="How familiar they are with this type of solution: 'none', 'basic', 'moderate', 'expert'"
    )
    brand_exposure: list[str] = Field(
        default_factory=list,
        description="Competitors or adjacent brands they have encountered (shapes contrast and positioning)"
    )
    past_failures: list[str] = Field(
        default_factory=list,
        description="Solutions or approaches they have tried that failed (determines skepticism triggers)"
    )
    trust_anchors: list[str] = Field(
        default_factory=list,
        description="Sources, people, or signals they trust (e.g. 'peer recommendations', 'case studies', 'G2 reviews')"
    )
    message_fatigue_level: str = Field(
        default="medium",
        description="How saturated they are with outreach in this category: 'low', 'medium', 'high', 'numb'"
    )


class SemanticDimension(BaseModel):
    """
    Language model: how this person communicates and what signals belonging.

    Tribal language is how people recognize each other as insiders.
    Using the wrong vocabulary is an instant trust-breaker.
    """

    tribal_vocabulary: list[str] = Field(
        description="Words and phrases that signal insider status (e.g. 'pipeline velocity', 'CAC payback', 'GTM motion')"
    )
    jargon_to_avoid: list[str] = Field(
        default_factory=list,
        description="Terms that signal outsider status or trigger skepticism (e.g. 'synergy', 'leverage', 'disruptive')"
    )
    preferred_communication_style: str = Field(
        default="direct",
        description="Preferred tone: 'formal', 'direct', 'casual', 'data-driven', 'storytelling', 'peer-to-peer'"
    )
    content_formats_trusted: list[str] = Field(
        default_factory=list,
        description="Formats they respond to (e.g. 'short punchy bullets', 'data tables', 'narrative stories', 'social proof')"
    )


class ICPProfile(BaseModel):
    """
    A complete Ideal Customer Profile across all four dimensions.

    This is the core data structure that drives Numi's simulation engine.
    An ICP profile encodes a synthetic person whose probability of action
    can be computed against any piece of marketing copy.
    """

    id: Optional[str] = Field(default=None, description="Optional identifier for this ICP")
    name: str = Field(description="Human-readable name for this persona (e.g. 'Overwhelmed VP Marketing at Series B')")
    description: Optional[str] = Field(default=None, description="Brief narrative summary of this persona")

    psychographic: PsychographicDimension
    environmental: EnvironmentalDimension
    historical: HistoricalDimension
    semantic: SemanticDimension

    class Config:
        json_schema_extra = {
            "example": {
                "name": "Overwhelmed VP Marketing at Series B SaaS",
                "description": "A VP of Marketing at a 50-person SaaS company, 18 months post-Series B, under pressure to 3x pipeline before next raise.",
                "psychographic": {
                    "primary_ambitions": ["Hit $5M ARR", "Build a repeatable GTM motion", "Get recognized as a strategic leader"],
                    "core_fears": ["Missing pipeline targets", "Being seen as a cost center", "Losing budget to product"],
                    "identity_statements": ["I'm data-driven", "I care about my team", "I build systems, not campaigns"],
                    "values": ["efficiency", "measurability", "team autonomy"],
                    "pain_points": ["Can't attribute revenue to marketing", "Agency burned us twice", "Too many tools, not enough signal"]
                },
                "environmental": {
                    "load_level": "high",
                    "decision_cycle": "solution-aware",
                    "team_size": "11-50",
                    "industry": "B2B SaaS",
                    "role": "VP of Marketing",
                    "current_pressures": ["Board wants 3x pipeline in 6 months", "Sales blaming marketing for quality leads", "Competitor just launched with lower price"]
                },
                "historical": {
                    "solution_awareness": "moderate",
                    "brand_exposure": ["HubSpot", "Salesforce", "6sense", "Bombora"],
                    "past_failures": ["ABM platform with no ROI", "Content agency that produced fluff", "3 SDR hires that didn't stick"],
                    "trust_anchors": ["Peer recommendations from Slack communities", "Revenue benchmarks and case studies", "Founders/practitioners over vendors"],
                    "message_fatigue_level": "high"
                },
                "semantic": {
                    "tribal_vocabulary": ["pipeline velocity", "CAC payback", "ICP fit", "GTM motion", "revenue attribution", "intent data"],
                    "jargon_to_avoid": ["synergy", "disruptive", "leverage", "game-changer", "unlock value"],
                    "preferred_communication_style": "direct",
                    "content_formats_trusted": ["short punchy bullets", "data benchmarks", "peer case studies"]
                }
            }
        }
