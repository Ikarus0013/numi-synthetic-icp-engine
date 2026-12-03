"""
Rewrite suggestion engine.

Given original marketing copy, an ICP, and the lowest-scoring dimension,
generates 2 alternative rewrites and auto-scores each one.
"""

import json
import re
import anthropic
from ..models.scoring import RewriteRequest, RewriteResponse, RewriteSuggestion, ScoringRequest
from .scorer import PoAScorer, DIMENSION_WEIGHTS


REWRITE_SYSTEM_PROMPT = """You are Numi's rewrite engine. Your job is to generate improved versions of marketing copy that specifically address a weak dimension in the ICP scoring.

You write copy that feels natural and human — not AI-generated. You preserve the original intent and channel format while surgically fixing the weakest dimension.

Return ONLY valid JSON, no preamble or explanation outside the JSON object."""


def _find_weakest_dimension(dimension_scores: dict[str, float]) -> str:
    """Return the dimension with the lowest score."""
    return min(dimension_scores, key=lambda k: dimension_scores[k])


def _dimension_description(dim: str) -> str:
    descriptions = {
        "psychographic": "fears, ambitions, identity, values, and emotional resonance with the ICP",
        "environmental": "role context, load level, decision stage, and situational relevance",
        "historical": "solution awareness, message fatigue, trust anchors, and past failures",
        "semantic": "tribal vocabulary, tone, jargon avoidance, and format preferences",
    }
    return descriptions.get(dim, dim)


def _build_rewrite_prompt(request: RewriteRequest, weakest_dim: str) -> str:
    icp_json = request.icp.model_dump()
    dim_scores_str = "\n".join(
        f"  {dim}: {score:.0f}/100"
        for dim, score in sorted(request.original_dimension_scores.items(), key=lambda x: x[1])
    )

    return f"""Generate 2 rewritten versions of this {request.channel} marketing copy. Focus specifically on improving the **{weakest_dim}** dimension, which scored lowest.

---
## ORIGINAL COPY (scored {request.original_score:.0f}/100)

{request.content}

---
## DIMENSION SCORES (lowest first)

{dim_scores_str}

---
## TARGET DIMENSION: {weakest_dim.upper()} ({request.original_dimension_scores.get(weakest_dim, 0):.0f}/100)

This dimension covers: {_dimension_description(weakest_dim)}

---
## ICP PROFILE: {request.icp.name}

{json.dumps(icp_json, indent=2)}

---
## INSTRUCTIONS

Write exactly 2 rewrite alternatives. Each must:
1. Specifically address the weakness in the **{weakest_dim}** dimension
2. Preserve the original channel format ({request.channel})
3. Keep the same core value proposition
4. Feel natural and human — not over-polished or AI-generated
5. Be a meaningfully different approach, not just word-swapping

---
## REQUIRED OUTPUT FORMAT

Return a single JSON object:

{{
  "rewrites": [
    {{
      "content": "<the full rewritten copy>",
      "rationale": "<one sentence: what specifically you changed and why it addresses {weakest_dim}>"
    }},
    {{
      "content": "<the full rewritten copy>",
      "rationale": "<one sentence: what specifically you changed and why it addresses {weakest_dim}>"
    }}
  ]
}}"""


class RewriteEngine:
    """
    Generates and scores rewrite suggestions for marketing copy.

    Identifies the lowest-scoring dimension, generates 2 alternative
    rewrites targeting that dimension, then auto-scores each one using
    the existing PoAScorer before returning results.
    """

    def __init__(self, model: str = "claude-opus-4-6"):
        self.client = anthropic.Anthropic()
        self.model = model
        self.scorer = PoAScorer(model=model)

    def suggest(self, request: RewriteRequest) -> RewriteResponse:
        weakest_dim = _find_weakest_dimension(request.original_dimension_scores)
        prompt = _build_rewrite_prompt(request, weakest_dim)

        message = self.client.messages.create(
            model=self.model,
            max_tokens=2000,
            system=REWRITE_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = message.content[0].text.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)

        result = json.loads(raw)

        suggestions: list[RewriteSuggestion] = []
        for rw in result.get("rewrites", []):
            score_req = ScoringRequest(
                content=rw["content"],
                icp=request.icp,
                channel=request.channel,
                context=request.context,
            )
            score_resp = self.scorer.score(score_req)

            dim_scores = {k: v.score for k, v in score_resp.dimensions.items()}
            delta = round(score_resp.poa_score - request.original_score, 1)

            suggestions.append(RewriteSuggestion(
                content=rw["content"],
                score=score_resp.poa_score,
                dimension_scores=dim_scores,
                delta=delta,
                rationale=rw["rationale"],
            ))

        all_lower = all(s.delta <= 0 for s in suggestions)

        return RewriteResponse(
            rewrites=suggestions,
            target_dimension=weakest_dim,
            all_lower=all_lower,
        )
