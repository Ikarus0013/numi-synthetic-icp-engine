"""
Persona generation pipeline.

Given seed attributes, generates a fully-specified synthetic ICP
persona that can be used immediately for PoA scoring.
"""

import json
import re
import anthropic
from ..models.icp import ICPProfile
from ..models.scoring import PersonaGenerationRequest


SYSTEM_PROMPT = """You are Numi's persona synthesis engine. Your role is to generate richly detailed, realistic ICP (Ideal Customer Profile) personas from seed descriptions.

You draw on deep knowledge of B2B buyer psychology, GTM motion patterns, and industry-specific language. You build personas that feel *real* - not generic templates, but specific humans with specific fears, histories, and languages.

Return ONLY valid JSON that matches the ICPProfile schema exactly. No preamble or explanation outside the JSON."""


def _build_generation_prompt(request: PersonaGenerationRequest) -> str:
    extras = []
    if request.industry:
        extras.append(f"Industry: {request.industry}")
    if request.role:
        extras.append(f"Role: {request.role}")
    if request.company_stage:
        extras.append(f"Company stage: {request.company_stage}")

    extra_context = "\n".join(extras) if extras else ""

    return f"""Generate a complete, richly detailed ICP persona from this seed description.

## SEED DESCRIPTION
{request.seed_description}

{extra_context}

## PERSONA NAME
{request.persona_name if request.persona_name else "Generate an evocative, specific name (e.g. 'Overwhelmed CMO at Series B SaaS, 18 months post-raise')"}

---
## REQUIRED OUTPUT

Return a JSON object matching this exact structure:

{{
  "name": "<evocative persona name>",
  "description": "<2-3 sentence narrative summary that brings this person to life>",
  "psychographic": {{
    "primary_ambitions": ["<3-5 specific ambitions>"],
    "core_fears": ["<3-5 specific fears>"],
    "identity_statements": ["<2-4 'I am...' statements>"],
    "values": ["<3-5 core values>"],
    "pain_points": ["<3-5 active pain points>"]
  }},
  "environmental": {{
    "load_level": "<low|medium|high|overwhelmed>",
    "decision_cycle": "<unaware|problem-aware|solution-aware|vendor-evaluating|ready-to-buy>",
    "team_size": "<solo|2-10|11-50|51-200|200+>",
    "industry": "<industry>",
    "role": "<job title>",
    "current_pressures": ["<2-4 specific active pressures>"]
  }},
  "historical": {{
    "solution_awareness": "<none|basic|moderate|expert>",
    "brand_exposure": ["<3-6 specific brands/tools they've encountered>"],
    "past_failures": ["<2-4 specific past failures or disappointments>"],
    "trust_anchors": ["<2-4 sources or signals they trust>"],
    "message_fatigue_level": "<low|medium|high|numb>"
  }},
  "semantic": {{
    "tribal_vocabulary": ["<5-8 insider terms they use>"],
    "jargon_to_avoid": ["<3-5 terms that trigger skepticism>"],
    "preferred_communication_style": "<formal|direct|casual|data-driven|storytelling|peer-to-peer>",
    "content_formats_trusted": ["<2-4 formats they respond to>"]
  }}
}}

Make it specific, realistic, and internally consistent. Avoid generic or clichéd answers."""


class PersonaGenerator:
    """
    Generates synthetic ICP personas from seed descriptions using Claude.
    """

    def __init__(self, model: str = "claude-opus-4-6"):
        self.client = anthropic.Anthropic()
        self.model = model

    def generate(self, request: PersonaGenerationRequest) -> ICPProfile:
        prompt = _build_generation_prompt(request)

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

        data = json.loads(raw)
        return ICPProfile(**data)
