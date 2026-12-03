"""
Probability of Action (PoA) scoring engine.

Given marketing copy and an ICP profile, scores the copy across
four dimensions and returns an overall PoA score with explanations.
"""

import json
import re
import anthropic
from ..models.icp import ICPProfile
from ..models.scoring import ScoringRequest, ScoringResponse, DimensionScore


POA_LABEL_MAP = [
    (80, "Very High"),
    (60, "High"),
    (40, "Moderate"),
    (20, "Low"),
    (0, "Very Low"),
]


def _poa_label(score: float) -> str:
    for threshold, label in POA_LABEL_MAP:
        if score >= threshold:
            return label
    return "Very Low"


DIMENSION_WEIGHTS = {
    "psychographic": 0.35,
    "environmental": 0.25,
    "historical": 0.20,
    "semantic": 0.20,
}


SYSTEM_PROMPT = """You are Numi's synthetic ICP simulation engine. Your role is to evaluate marketing copy from the perspective of a specific Ideal Customer Profile (ICP) and determine the Probability of Action (PoA).

You think *as the ICP* - deeply inhabiting their mindset, fears, ambitions, context, history, and language. You assess how the copy lands given who they are, what they've seen, and where they are right now.

You are precise, evidence-based, and honest. A score of 75 means something specific and different from 45. Never hedge or give safe middle scores - score with conviction based on the evidence in the copy.

Return ONLY valid JSON, no preamble or explanation outside the JSON object."""

# Channel-specific evaluation criteria injected into scoring prompts.
# Keys must match the values sent by the UI channel selector.
CHANNEL_CRITERIA: dict[str, str] = {
    # ── LinkedIn organic post ────────────────────────────────────────────────
    "linkedin": """**Channel-specific evaluation: LinkedIn Organic Post**
LinkedIn's algorithm prioritises content that drives comments and dwell time, not likes.
Evaluate against these channel mechanics:
- First-line scroll-stop: the first 2 lines appear before "see more" — do they create an open loop that makes the ICP keep reading?
- Comment-worthiness: does the post invite a response, debate, or "I've experienced this too"? Comments drive 3–5× more algorithmic reach than likes.
- Native content penalty awareness: posts with external links in the body are suppressed by LinkedIn; copy should be self-contained.
- Hook clarity for the ICP's context: does the opening line name a specific situation, fear, or outcome the ICP immediately recognises?
- Length & format fit: posts optimised for LinkedIn use short punchy lines, white space, and no walls of text. Is this formatted for the feed?
- Credibility through specificity: vague claims ("I help companies grow") score low; specific, verifiable claims score high.
- Ends with a prompt: does the closing line invite comments or a next step without a hard pitch?""",

    # ── LinkedIn DM / connection request ────────────────────────────────────
    "outbound_dm": """**Channel-specific evaluation: LinkedIn DM / Connection Request**
- Connection request ≤300 chars or DM format appropriateness
- LinkedIn-native peer-to-peer tone — not corporate broadcast
- Profile context awareness — does it feel like they actually looked at the person?
- Response friction — is the ask so small that saying yes is effortless?
- Credibility signals — why is the sender worth responding to?
- Avoids automation signals: mass-scale language, zero personalisation, generic openers""",

    # ── Cold email ───────────────────────────────────────────────────────────
    "cold_email": """**Channel-specific evaluation: Cold Email**
Cold email has three micro-decisions: open, read, reply. Score each:
- Subject line open-worthiness: given their message fatigue level, will this subject earn an open? Curiosity without being clickbait, specific without being creepy.
- Opening line (first sentence): the 3-second decision. Does it earn "tell me more" or "archive"? No "I hope this finds you well", no "My name is…" — it should name a specific situation they're in.
- Value clarity in a 10-second scan: can the ICP understand what you do and why it matters to them in one glance?
- Relevance signals: does it feel written for them (their role, their industry, their problem) or blasted to 10,000?
- CTA: single, specific, low-friction ask. "Do you have 15 minutes Thursday?" beats "Would you be open to learning more?"
- Length: cold email should be 80–150 words max. Every extra word reduces reply rate.
- Spam risk: avoid: all caps, excessive punctuation, "limited time", "act now", generic superlatives.""",

    # ── Ad copy ──────────────────────────────────────────────────────────────
    "ad_copy": """**Channel-specific evaluation: Ad Copy (Paid / Display / Social)**
Ad copy competes in a feed or SERP where attention is measured in milliseconds. Score:
- Scroll-stop power: does the headline interrupt the ICP's autopilot? Does it name their exact situation or outcome?
- Message match: does the ad promise align with what the ICP actually searches for or cares about right now?
- 2-second scan test: does the full value proposition land in one fast read with no re-reads required?
- Offer clarity: is the specific thing being offered immediately obvious (not "learn more" vagueness)?
- Specificity over superlatives: "reduce ramp time by 40%" beats "the most powerful sales tool". Does this ad use concrete claims?
- ICP fit in the creative: does the headline or body speak to a specific pain point, role, or outcome the ICP recognises as their own?
- CTA conviction: is the next step clear and does it match the ad's promise?""",

    # ── Blog post / long-form ────────────────────────────────────────────────
    "blog_post": """**Channel-specific evaluation: Blog Post / Long-Form Content**
B2B blog posts serve two jobs: SEO discovery and ICP trust-building. Score:
- Intro hook: do the first 2–3 sentences earn continued reading? Does the ICP recognise their problem immediately?
- Premise clarity: does the post make a clear, specific argument — or is it vague "thought leadership"?
- Practical density: does it deliver specific, actionable insight — or just frameworks and platitudes?
- ICP specificity: is this written for a specific persona (e.g. "VP Sales at Series B SaaS") or for everyone (and therefore no one)?
- Trust-building elements: does it reference real data, specific examples, or the author's direct experience?
- Readability for a busy reader: is it skimmable? Do subheadings make the value clear without reading body copy?
- CTA appropriateness: does the end CTA match where a blog reader is in the funnel (top-of-funnel: subscribe or download; not "book a demo")?""",

    # ── SMS ──────────────────────────────────────────────────────────────────
    "sms": """**Channel-specific evaluation: SMS**
- Character economy: must land the message in ≤160 chars without feeling truncated
- Justified interruption: SMS implies time-sensitivity; does the copy justify breaking attention?
- Opt-in context: does the ICP know why they're receiving this?
- Tone: SMS is intimate and direct; formal language kills trust
- CTA: single-tap next step, no ambiguity
- Spam avoidance: no ALL CAPS, excessive punctuation, or mass-blast language""",

    # ── Landing page ─────────────────────────────────────────────────────────
    "landing_page": """**Channel-specific evaluation: Landing Page**
- Above-the-fold headline: does it immediately confirm "I'm in the right place" for the ICP?
- Hero clarity: value prop in one sentence for someone with 8 seconds of attention
- Objection handling: does it proactively address the ICP's specific skepticism and past failures?
- Social proof quality: are trust signals relevant to this ICP's industry, role, and company stage?
- CTA clarity: primary action obvious and low-risk
- Narrative flow: does it guide the ICP through awareness → desire → action?""",

    # ── Cold call script ─────────────────────────────────────────────────────
    "cold_call_script": """**Channel-specific evaluation: Cold Call Script / Talk Track**
- Opening hook: does the first 15 seconds earn "tell me more" instead of a hang-up?
- Pattern interrupt: does it break the "I'm getting sold to" reflex immediately?
- Pain trigger: does it name a specific situation the ICP recognises as their own?
- Permission-based progression: micro-yeses before pitching?
- Voicemail: if going to VM, does the message warrant a callback?
- Natural conversation: does it sound like a human, not a script being read?""",

    # ── Aliases kept for backward-compat with legacy history records ──────────
    "email": """**Channel-specific evaluation: Cold Email**
- Subject line open-worthiness given message fatigue
- Opening line earns 3 more seconds of attention
- Value prop scannable in 10 seconds
- CTA: single, specific, low-friction ask
- Length: short (cold email brevity signals respect)
- Personalization signals — feels written for them""",

    "paid_ad": """**Channel-specific evaluation: Paid Ad (Display/Search)**
- Headline stopping power in a feed or SERP
- Message match to ICP desire
- 2-second scan value clarity
- Offer specificity
- CTA conviction""",
}

DEFAULT_CHANNEL_CRITERIA = "**Channel context:** Evaluate for general marketing appropriateness across channels."

# Channel-specific dimension weight overrides.
# Where channel mechanics emphasise different ICP dimensions, we adjust weights.
# Defaults: psychographic 35%, environmental 25%, historical 20%, semantic 20%
CHANNEL_WEIGHTS: dict[str, dict[str, float]] = {
    "linkedin": {
        # LinkedIn posts live or die on vocabulary fit and hook — semantic matters more
        "psychographic": 0.35,
        "environmental": 0.20,
        "historical": 0.15,
        "semantic": 0.30,
    },
    "outbound_dm": {
        "psychographic": 0.30,
        "environmental": 0.30,
        "historical": 0.20,
        "semantic": 0.20,
    },
    "cold_email": {
        # Email: historical (fatigue/trust) and psychographic are paramount
        "psychographic": 0.35,
        "environmental": 0.20,
        "historical": 0.30,
        "semantic": 0.15,
    },
    "ad_copy": {
        # Ads: semantic (vocabulary, hook) and psychographic (desire) dominate
        "psychographic": 0.40,
        "environmental": 0.15,
        "historical": 0.10,
        "semantic": 0.35,
    },
    "blog_post": {
        "psychographic": 0.30,
        "environmental": 0.20,
        "historical": 0.25,
        "semantic": 0.25,
    },
    "sms": {
        "psychographic": 0.25,
        "environmental": 0.35,
        "historical": 0.20,
        "semantic": 0.20,
    },
    "landing_page": {
        "psychographic": 0.35,
        "environmental": 0.20,
        "historical": 0.25,
        "semantic": 0.20,
    },
    "cold_call_script": {
        "psychographic": 0.35,
        "environmental": 0.30,
        "historical": 0.20,
        "semantic": 0.15,
    },
}


def _build_scoring_prompt(request: ScoringRequest) -> str:
    icp = request.icp
    icp_json = icp.model_dump()
    channel = request.channel or "cold_email"
    channel_guidance = CHANNEL_CRITERIA.get(channel, DEFAULT_CHANNEL_CRITERIA)
    weights = CHANNEL_WEIGHTS.get(channel, DIMENSION_WEIGHTS)

    return f"""Evaluate the following {channel} marketing copy against this ICP profile. Score each dimension 0-100, then compute the overall PoA.

---
## MARKETING COPY (channel: {channel})

{request.content}

{f'## CAMPAIGN CONTEXT\n{request.context}' if request.context else ''}

---
## ICP PROFILE: {icp.name}

{json.dumps(icp_json, indent=2)}

---
## SCORING INSTRUCTIONS

Score each dimension 0–100 based on how well the copy resonates with that aspect of the ICP.
The channel-specific weights below reflect how much each dimension actually drives action on {channel}:

**psychographic** (weight: {int(weights['psychographic']*100)}%) - Does the copy speak to their fears, ambitions, identity, and values? Does it make them feel "this is written for me"?

**environmental** (weight: {int(weights['environmental']*100)}%) - Is the copy appropriate for their current load, decision stage, role, and pressures? Does it meet them where they are?

**historical** (weight: {int(weights['historical']*100)}%) - Does the copy account for their prior exposure, solution awareness, and past failures? Does it earn trust given their skepticism and message fatigue?

**semantic** (weight: {int(weights['semantic']*100)}%) - Does the copy use their tribal vocabulary? Does it avoid red-flag jargon? Does the tone and format match their preferences?

{channel_guidance}

---
## REQUIRED OUTPUT FORMAT

Return a single JSON object with this exact structure:

{{
  "dimensions": {{
    "psychographic": {{
      "score": <0-100>,
      "explanation": "<1-2 sentence assessment>",
      "strengths": ["<specific element that worked>", ...],
      "gaps": ["<specific element that missed>", ...],
      "suggestions": ["<concrete improvement>", ...]
    }},
    "environmental": {{
      "score": <0-100>,
      "explanation": "<1-2 sentence assessment>",
      "strengths": [...],
      "gaps": [...],
      "suggestions": [...]
    }},
    "historical": {{
      "score": <0-100>,
      "explanation": "<1-2 sentence assessment>",
      "strengths": [...],
      "gaps": [...],
      "suggestions": [...]
    }},
    "semantic": {{
      "score": <0-100>,
      "explanation": "<1-2 sentence assessment>",
      "strengths": [...],
      "gaps": [...],
      "suggestions": [...]
    }}
  }},
  "overall_explanation": "<2-3 sentence plain-language summary of the PoA assessment>",
  "top_strengths": ["<strength 1>", "<strength 2>", "<strength 3>"],
  "top_improvements": ["<improvement 1>", "<improvement 2>", "<improvement 3>"]
}}"""


class PoAScorer:
    """
    Scores marketing copy against an ICP profile using Claude as the
    simulation engine.

    Each dimension is evaluated holistically in a single call to keep
    context coherent - Claude inhabits the full ICP persona and assesses
    each dimension from that perspective.

    If calibrated dimension weights are passed, they override the global
    defaults - allowing the self-calibrating feedback loop to improve
    prediction accuracy for each ICP over time.
    """

    def __init__(self, model: str = "claude-opus-4-6"):
        self.client = anthropic.Anthropic()
        self.model = model

    def score(
        self,
        request: ScoringRequest,
        calibrated_weights: dict[str, float] | None = None,
    ) -> ScoringResponse:
        channel = request.channel or "cold_email"
        prompt = _build_scoring_prompt(request)

        message = self.client.messages.create(
            model=self.model,
            max_tokens=2000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )

        raw = message.content[0].text.strip()

        # Strip markdown code fences if present
        if raw.startswith("```"):
            raw = re.sub(r"^```(?:json)?\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)

        result = json.loads(raw)

        dimension_scores = {}
        for dim_name, dim_data in result["dimensions"].items():
            dimension_scores[dim_name] = DimensionScore(**dim_data)

        # Priority: calibrated > channel-specific > global defaults
        weights = (
            calibrated_weights
            or CHANNEL_WEIGHTS.get(channel)
            or DIMENSION_WEIGHTS
        )

        poa_score = sum(
            dimension_scores[dim].score * weight
            for dim, weight in weights.items()
            if dim in dimension_scores
        )

        return ScoringResponse(
            poa_score=round(poa_score, 1),
            poa_label=_poa_label(poa_score),
            dimensions=dimension_scores,
            overall_explanation=result["overall_explanation"],
            top_strengths=result.get("top_strengths", []),
            top_improvements=result.get("top_improvements", []),
            icp_name=request.icp.name,
            channel=channel,
        )
