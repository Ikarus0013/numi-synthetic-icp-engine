"""
Structural tests - validate schemas and scoring logic without live API calls.
"""

import sys, json
sys.path.insert(0, "/Users/ronjrvancann/Desktop/secret")

from unittest.mock import patch, MagicMock
from src.models.icp import (
    ICPProfile, PsychographicDimension, EnvironmentalDimension,
    HistoricalDimension, SemanticDimension,
)
from src.models.scoring import ScoringRequest, ScoringResponse, DimensionScore, PersonaGenerationRequest
from src.engine.scorer import PoAScorer, _poa_label, DIMENSION_WEIGHTS


# ─── Schema tests ─────────────────────────────────────────────────────────────

print("=== Schema validation ===")

icp = ICPProfile(
    name="Test ICP",
    psychographic=PsychographicDimension(
        primary_ambitions=["grow revenue"],
        core_fears=["losing customers"],
    ),
    environmental=EnvironmentalDimension(
        load_level="high",
        decision_cycle="solution-aware",
    ),
    historical=HistoricalDimension(
        solution_awareness="moderate",
    ),
    semantic=SemanticDimension(
        tribal_vocabulary=["CAC", "pipeline velocity"],
    ),
)
print(f"  ✓ ICPProfile created: {icp.name}")

req = ScoringRequest(content="Test marketing copy", icp=icp, channel="email")
print(f"  ✓ ScoringRequest created, channel={req.channel}")

gen_req = PersonaGenerationRequest(seed_description="VP Marketing at B2B SaaS")
print(f"  ✓ PersonaGenerationRequest created: {gen_req.seed_description}")


# ─── Label mapping tests ──────────────────────────────────────────────────────

print("\n=== PoA label mapping ===")
assert _poa_label(85) == "Very High", f"got {_poa_label(85)}"
assert _poa_label(70) == "High"
assert _poa_label(50) == "Moderate"
assert _poa_label(30) == "Low"
assert _poa_label(10) == "Very Low"
print("  ✓ All label thresholds correct")


# ─── Weight sum test ──────────────────────────────────────────────────────────

print("\n=== Dimension weights ===")
total = sum(DIMENSION_WEIGHTS.values())
assert abs(total - 1.0) < 0.001, f"weights don't sum to 1.0: {total}"
print(f"  ✓ Weights sum to 1.0 ({total})")


# ─── Scorer mock test ─────────────────────────────────────────────────────────

print("\n=== Scorer mock (no API call) ===")

mock_response_json = {
    "dimensions": {
        "psychographic": {
            "score": 78,
            "explanation": "Strong alignment with fears and ambitions.",
            "strengths": ["Addresses pipeline fear directly"],
            "gaps": ["Misses identity statement"],
            "suggestions": ["Reference data-driven identity"]
        },
        "environmental": {
            "score": 65,
            "explanation": "Appropriate for high-load buyer, but misses urgency signal.",
            "strengths": ["Short and scannable"],
            "gaps": ["No time-to-value signal"],
            "suggestions": ["Add 'in 15 minutes' hook"]
        },
        "historical": {
            "score": 70,
            "explanation": "Acknowledges agency fatigue well.",
            "strengths": ["Explicit 'not an agency' contrast"],
            "gaps": ["No social proof for skeptics"],
            "suggestions": ["Add a benchmark statistic"]
        },
        "semantic": {
            "score": 82,
            "explanation": "Uses tribal vocabulary effectively.",
            "strengths": ["pipeline velocity", "ICP fit language"],
            "gaps": [],
            "suggestions": []
        }
    },
    "overall_explanation": "This copy lands well psychographically and semantically but could improve environmental fit.",
    "top_strengths": ["Tribal vocabulary", "Addresses core fears", "Short and direct"],
    "top_improvements": ["Add time-to-value signal", "Include social proof", "Reference their identity"]
}

mock_message = MagicMock()
mock_message.content = [MagicMock(text=json.dumps(mock_response_json))]

scorer = PoAScorer()
with patch.object(scorer.client.messages, "create", return_value=mock_message):
    result = scorer.score(req)

expected_poa = (78 * 0.35) + (65 * 0.25) + (70 * 0.20) + (82 * 0.20)
assert abs(result.poa_score - round(expected_poa, 1)) < 0.01, f"PoA mismatch: {result.poa_score} vs {expected_poa}"
assert result.poa_label == "High"
assert len(result.dimensions) == 4
assert result.dimensions["psychographic"].score == 78
assert result.dimensions["semantic"].score == 82
assert result.icp_name == "Test ICP"
assert result.channel == "email"
print(f"  ✓ Weighted PoA: {result.poa_score:.1f}% ({result.poa_label})")
print(f"  ✓ All 4 dimensions scored correctly")
print(f"  ✓ Top strengths: {result.top_strengths}")


# ─── JSON serialization test ──────────────────────────────────────────────────

print("\n=== JSON serialization ===")
result_json = result.model_dump()
assert "poa_score" in result_json
assert "dimensions" in result_json
assert "psychographic" in result_json["dimensions"]
serialized = json.dumps(result_json)
assert len(serialized) > 100
print(f"  ✓ ScoringResponse serializes to {len(serialized)} bytes of JSON")

icp_json = icp.model_dump()
assert icp_json["name"] == "Test ICP"
assert "psychographic" in icp_json
print(f"  ✓ ICPProfile serializes cleanly")


print("\n✓ All structural tests passed")
