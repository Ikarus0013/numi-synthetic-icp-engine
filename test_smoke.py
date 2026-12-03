"""
Smoke test for the Numi Synthetic ICP Engine.
Tests both the persona generator and PoA scorer end-to-end.
"""

import sys
sys.path.insert(0, "/Users/ronjrvancann/Desktop/secret")

from src.models.icp import (
    ICPProfile,
    PsychographicDimension,
    EnvironmentalDimension,
    HistoricalDimension,
    SemanticDimension,
)
from src.models.scoring import ScoringRequest, PersonaGenerationRequest
from src.engine.scorer import PoAScorer
from src.engine.generator import PersonaGenerator


# ─── Build a test ICP manually ───────────────────────────────────────────────

test_icp = ICPProfile(
    name="Overwhelmed VP Marketing at Series B SaaS",
    description="A VP of Marketing at a 50-person SaaS company, 18 months post-Series B, under pressure to 3x pipeline before next raise.",
    psychographic=PsychographicDimension(
        primary_ambitions=["Hit $5M ARR", "Build a repeatable GTM motion", "Get recognized as a strategic leader"],
        core_fears=["Missing pipeline targets", "Being seen as a cost center", "Losing budget to product"],
        identity_statements=["I'm data-driven", "I care about my team", "I build systems, not campaigns"],
        values=["efficiency", "measurability", "team autonomy"],
        pain_points=["Can't attribute revenue to marketing", "Agency burned us twice", "Too many tools, not enough signal"],
    ),
    environmental=EnvironmentalDimension(
        load_level="high",
        decision_cycle="solution-aware",
        team_size="11-50",
        industry="B2B SaaS",
        role="VP of Marketing",
        current_pressures=["Board wants 3x pipeline in 6 months", "Sales blaming marketing for quality leads"],
    ),
    historical=HistoricalDimension(
        solution_awareness="moderate",
        brand_exposure=["HubSpot", "Salesforce", "6sense", "Bombora"],
        past_failures=["ABM platform with no ROI", "Content agency that produced fluff"],
        trust_anchors=["Peer recommendations from Slack communities", "Revenue benchmarks and case studies"],
        message_fatigue_level="high",
    ),
    semantic=SemanticDimension(
        tribal_vocabulary=["pipeline velocity", "CAC payback", "ICP fit", "GTM motion", "revenue attribution"],
        jargon_to_avoid=["synergy", "disruptive", "leverage", "game-changer"],
        preferred_communication_style="direct",
        content_formats_trusted=["short punchy bullets", "data benchmarks", "peer case studies"],
    ),
)

# ─── Test 1: PoA Scoring ──────────────────────────────────────────────────────

print("\n=== TEST 1: PoA Scoring ===\n")

marketing_copy = """Hey [Name],

Most marketing teams at your stage are generating 2x the pipeline you are - not because they're spending more, but because they know exactly which messages land for which buyers.

Numi lets you test any email, ad, or LinkedIn message against your ICP before you send it. You get a scored breakdown across psychographic fit, message timing, language resonance, and buyer history - plus concrete fixes.

Three things it's not:
• Another analytics tool you have to babysit
• A generic AI writing assistant
• A six-month implementation

15-minute demo? I'll show you a live simulation on your actual copy.

– Alex
"""

scorer = PoAScorer()
request = ScoringRequest(content=marketing_copy, icp=test_icp, channel="email")
result = scorer.score(request)

print(f"ICP: {result.icp_name}")
print(f"Channel: {result.channel}")
print(f"PoA Score: {result.poa_score:.1f}% ({result.poa_label})")
print(f"\nOverall: {result.overall_explanation}")
print("\nDimension Scores:")
for dim_name, dim_score in result.dimensions.items():
    print(f"  {dim_name:>14}: {dim_score.score:.0f}/100 - {dim_score.explanation}")

print("\nTop Strengths:")
for s in result.top_strengths:
    print(f"  + {s}")

print("\nTop Improvements:")
for i in result.top_improvements:
    print(f"  → {i}")


# ─── Test 2: Persona Generation ───────────────────────────────────────────────

print("\n\n=== TEST 2: Persona Generation ===\n")

generator = PersonaGenerator()
gen_request = PersonaGenerationRequest(
    seed_description="Head of Engineering at a fintech startup, 18 months post-Series A, team is 8 engineers, under pressure to reduce incident rate and improve deployment frequency",
    industry="fintech",
    role="Head of Engineering",
    company_stage="Series A",
)
persona = generator.generate(gen_request)

print(f"Generated persona: {persona.name}")
print(f"Description: {persona.description}")
print(f"\nCore Fears: {persona.psychographic.core_fears}")
print(f"Primary Ambitions: {persona.psychographic.primary_ambitions}")
print(f"Load Level: {persona.environmental.load_level}")
print(f"Decision Cycle: {persona.environmental.decision_cycle}")
print(f"Tribal Vocab: {persona.semantic.tribal_vocabulary}")

print("\n✓ Smoke tests passed")
