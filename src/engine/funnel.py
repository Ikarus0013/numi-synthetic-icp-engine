"""
Multi-touch funnel simulation engine.

Scores each touch in a sequence individually, then applies:
- Sequence fatigue penalties (later touches to a saturated ICP score lower)
- Cumulative conversion probability modeling
- Sequence-level coherence analysis
"""

import json
import re
import anthropic
from ..models.funnel import (
    FunnelSimulationRequest,
    FunnelSimulationResponse,
    FunnelTouch,
    TouchResult,
)
from ..models.scoring import ScoringRequest
from .scorer import PoAScorer, POA_LABEL_MAP, _poa_label


# Fatigue penalty by touch index and ICP message_fatigue_level
# Each entry: (fatigue_level, [penalty_step1, penalty_step2, ...penalty_step10])
# Penalty is a fraction subtracted from the raw PoA score (0 = no penalty)
_FATIGUE_CURVES: dict[str, list[float]] = {
    "low":        [0.00, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09],
    "medium":     [0.00, 0.03, 0.05, 0.08, 0.11, 0.14, 0.17, 0.20, 0.23, 0.26],
    "high":       [0.00, 0.06, 0.10, 0.15, 0.20, 0.25, 0.30, 0.34, 0.38, 0.42],
    "numb":       [0.00, 0.10, 0.18, 0.26, 0.33, 0.40, 0.46, 0.51, 0.55, 0.59],
}

SEQUENCE_ANALYSIS_SYSTEM_PROMPT = """You are Numi's funnel analysis engine. You analyze multi-touch outbound sequences and assess their effectiveness as a coherent whole.

You think like an experienced GTM operator who has run thousands of sequences. You identify narrative consistency, escalation logic, fatigue risks, and missed opportunities across the full sequence arc.

Return ONLY valid JSON, no preamble or explanation."""


def _build_sequence_analysis_prompt(
    request: FunnelSimulationRequest,
    touch_results: list[TouchResult],
) -> str:
    touch_summaries = []
    for tr in touch_results:
        touch_summaries.append({
            "step": tr.step,
            "channel": tr.channel,
            "label": tr.label or f"Step {tr.step}",
            "poa_score": tr.poa_score,
            "fatigue_penalty": tr.fatigue_penalty,
            "adjusted_score": round(tr.poa_score * (1 - tr.fatigue_penalty), 1),
            "key_insight": tr.key_insight,
        })

    # Include funnel_stage in summaries if provided
    for i, tr in enumerate(touch_results):
        stage = request.touches[i].funnel_stage if i < len(request.touches) else None
        if stage:
            touch_summaries[i]["funnel_stage"] = stage

    return f"""Analyze this multi-touch outbound sequence for ICP: {request.icp.name}

## FUNNEL GOAL
{request.funnel_goal or "Not specified"}

## ICP SUMMARY
- Role: {request.icp.environmental.role}
- Industry: {request.icp.environmental.industry}
- Decision stage: {request.icp.environmental.decision_cycle}
- Message fatigue: {request.icp.historical.message_fatigue_level}
- Core fears: {', '.join(request.icp.psychographic.core_fears[:2])}

## TOUCH-BY-TOUCH SCORES
{json.dumps(touch_summaries, indent=2)}

## ANALYSIS INSTRUCTIONS

Evaluate the sequence as a whole across these coherence dimensions:
1. **Narrative consistency** (0-100): Does the core message stay consistent across all touchpoints? Does each touch build on the previous one?
2. **Commitment escalation** (0-100): Does each touchpoint appropriately increase the ask as the buyer moves down the funnel? Is the CTA progression logical?
3. **Tone coherence** (0-100): Does the voice/tone shift appropriately as the buyer moves through the funnel? (Informal → more specific, not jarring)
4. **Message fatigue risk** (0-100, inverted — 100 = low fatigue, 0 = high fatigue): Are claims repeated too many times? Is the sequence too long?
5. **Gap risk** (0-100, inverted — 100 = no gaps, 0 = critical gaps): Are there missing touchpoints that leave the buyer without a next step?

The overall coherence_score is the average of all five dimensions.

Also identify: which single touchpoint (by step number) is the weakest link — the one that, if improved, would most improve the sequence.

## REQUIRED OUTPUT

Return a JSON object:
{{
  "coherence_score": <number 0-100>,
  "coherence_dimensions": {{
    "narrative_consistency": <0-100>,
    "commitment_escalation": <0-100>,
    "tone_coherence": <0-100>,
    "message_fatigue_risk": <0-100>,
    "gap_risk": <0-100>
  }},
  "weakest_link_step": <step number>,
  "weakest_link_explanation": "<specific explanation of why this step is the limiting factor and how to fix it>",
  "sequence_strengths": ["<strength 1>", "<strength 2>", "<strength 3>"],
  "sequence_gaps": ["<gap 1>", "<gap 2>", "<gap 3>"],
  "sequence_recommendations": ["<recommendation 1>", "<recommendation 2>", "<recommendation 3>"]
}}"""


class FunnelSimulator:
    """
    Simulates a multi-touch marketing sequence against an ICP.

    For each touch, scores the copy using the PoA scorer, then applies
    a fatigue penalty based on the ICP's message_fatigue_level and position
    in the sequence. Produces a per-touch breakdown plus sequence-level insights.
    """

    def __init__(self, model: str = "claude-opus-4-6"):
        self.scorer = PoAScorer(model=model)
        self.client = anthropic.Anthropic()
        self.model = model

    def _fatigue_penalty(self, step_index: int, fatigue_level: str) -> float:
        """Return the fatigue penalty (0-1) for a given step (0-indexed) and fatigue level."""
        curve = _FATIGUE_CURVES.get(fatigue_level, _FATIGUE_CURVES["medium"])
        idx = min(step_index, len(curve) - 1)
        return curve[idx]

    def _engagement_probability(self, adjusted_poa: float) -> float:
        """Convert an adjusted PoA score to an engagement probability (0-1)."""
        # Simple sigmoid-like mapping: PoA 50 → ~20% engagement, PoA 80 → ~55%
        # Cold outreach engagement rates are inherently low even for well-scored copy
        return round(max(0.01, min(0.90, (adjusted_poa / 100) * 0.7)), 3)

    def simulate(self, request: FunnelSimulationRequest) -> FunnelSimulationResponse:
        fatigue_level = request.icp.historical.message_fatigue_level or "medium"
        touch_results: list[TouchResult] = []

        cumulative_non_engage = 1.0  # probability of NOT having converted yet

        for idx, touch in enumerate(request.touches):
            scoring_req = ScoringRequest(
                content=touch.content,
                icp=request.icp,
                channel=touch.channel,
                context=touch.context,
            )
            score_result = self.scorer.score(scoring_req)

            fatigue = self._fatigue_penalty(idx, fatigue_level)
            adjusted_poa = round(score_result.poa_score * (1 - fatigue), 1)
            eng_prob = self._engagement_probability(adjusted_poa)

            # Cumulative conversion: probability of engaging at this step given not already converted
            step_conversion = cumulative_non_engage * eng_prob
            cumulative_non_engage = cumulative_non_engage * (1 - eng_prob)
            cumulative_prob = round(1 - cumulative_non_engage, 3)

            # Key insight: pick the most impactful suggestion from this touch's top_improvements
            key_insight = (
                score_result.top_improvements[0]
                if score_result.top_improvements
                else score_result.overall_explanation[:120]
            )

            dim_scores = {k: v.score for k, v in score_result.dimensions.items()}

            touch_results.append(TouchResult(
                step=touch.step,
                channel=touch.channel,
                label=touch.label,
                poa_score=adjusted_poa,
                poa_label=_poa_label(adjusted_poa),
                engagement_probability=eng_prob,
                cumulative_conversion_probability=cumulative_prob,
                dimension_scores=dim_scores,
                fatigue_penalty=fatigue,
                key_insight=key_insight,
                scoring_detail=score_result,
            ))

        # Overall funnel score: weighted average (earlier touches weighted more)
        weights = [1 / (i + 1) for i in range(len(touch_results))]
        total_weight = sum(weights)
        overall_score = sum(
            tr.poa_score * w for tr, w in zip(touch_results, weights)
        ) / total_weight
        overall_score = round(overall_score, 1)

        projected_conversion = round(touch_results[-1].cumulative_conversion_probability * 100, 2)

        best_touch = max(touch_results, key=lambda t: t.poa_score)
        weakest_touch = min(touch_results, key=lambda t: t.poa_score)

        # Sequence-level analysis via Claude
        sequence_insights = self._analyze_sequence(request, touch_results)

        return FunnelSimulationResponse(
            icp_name=request.icp.name,
            funnel_goal=request.funnel_goal,
            total_touches=len(touch_results),
            overall_funnel_score=overall_score,
            overall_funnel_label=_poa_label(overall_score),
            projected_conversion_rate=projected_conversion,
            touches=touch_results,
            sequence_strengths=sequence_insights.get("sequence_strengths", []),
            sequence_gaps=sequence_insights.get("sequence_gaps", []),
            sequence_recommendations=sequence_insights.get("sequence_recommendations", []),
            best_touch=best_touch.step,
            weakest_touch=weakest_touch.step,
            coherence_score=sequence_insights.get("coherence_score"),
            coherence_dimensions=sequence_insights.get("coherence_dimensions"),
            weakest_link_explanation=sequence_insights.get("weakest_link_explanation"),
        )

    def _analyze_sequence(
        self,
        request: FunnelSimulationRequest,
        touch_results: list[TouchResult],
    ) -> dict:
        prompt = _build_sequence_analysis_prompt(request, touch_results)
        try:
            message = self.client.messages.create(
                model=self.model,
                max_tokens=1200,
                system=SEQUENCE_ANALYSIS_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
            )
            raw = message.content[0].text.strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?\n?", "", raw)
                raw = re.sub(r"\n?```$", "", raw)
            return json.loads(raw)
        except Exception:
            return {
                "coherence_score": None,
                "coherence_dimensions": None,
                "weakest_link_explanation": None,
                "sequence_strengths": [],
                "sequence_gaps": [],
                "sequence_recommendations": [],
            }
