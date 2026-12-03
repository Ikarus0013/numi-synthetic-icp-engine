"""
M16 — Numi-suggested experiment backlog generator.

Analyzes goal, 30-day history, outcome patterns, and channel portfolio
to produce 5 ranked, data-grounded experiment suggestions.
"""

import anthropic
import json
import re
import statistics
from datetime import datetime, timezone, timedelta

from ..storage.history import list_history
from ..storage.goal import load_goal
from ..storage.channel_weights import load_all as load_channel_weights


class ExperimentSuggestionEngine:

    def suggest(self) -> list[dict]:
        """
        Generate 5 ranked experiment suggestions grounded in real data.
        Returns list of suggestion dicts ready to store.
        """
        now = datetime.now(timezone.utc)
        cutoff_30d = now - timedelta(days=30)

        all_records, _ = list_history(limit=500)
        goal = load_goal()

        def _parse_ts(r):
            try:
                ts = r.get("timestamp", "")
                dt = datetime.fromisoformat(ts)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                return None

        recent = [r for r in all_records if (ts := _parse_ts(r)) and ts >= cutoff_30d]

        data_summary = self._build_data_summary(recent, goal)
        prompt = self._build_prompt(data_summary, goal)

        client = anthropic.Anthropic()
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = message.content[0].text.strip()

        fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
        if fence:
            raw = fence.group(1).strip()

        parsed = json.loads(raw)
        return parsed.get("suggestions", [])

    def _build_data_summary(self, recent: list[dict], goal: dict | None) -> dict:
        if not recent:
            return {"channels": [], "total_scored": 0, "outcomes": [], "patterns": []}

        by_channel: dict[str, list] = {}
        for r in recent:
            ch = (r.get("channel") or "unknown").lower()
            by_channel.setdefault(ch, [])
            by_channel[ch].append(r)

        channels = []
        for ch, recs in by_channel.items():
            scores = [r["score"] for r in recs if isinstance(r.get("score"), (int, float))]
            with_outcome = [r for r in recs if r.get("outcome") is not None]
            published = [r for r in recs if r.get("published")]

            avg_score = round(statistics.mean(scores), 1) if scores else None
            high_score = [r for r in recs if isinstance(r.get("score"), (int, float)) and r["score"] >= 70]
            low_score = [r for r in recs if isinstance(r.get("score"), (int, float)) and r["score"] < 50]

            channels.append({
                "channel": ch,
                "scored": len(recs),
                "published": len(published),
                "avg_score": avg_score,
                "high_performers": len(high_score),
                "low_performers": len(low_score),
                "outcomes_logged": len(with_outcome),
            })

        # Find patterns from outcome data
        patterns = []
        outcome_records = [r for r in recent if r.get("outcome") is not None]
        if len(outcome_records) >= 3:
            for r in outcome_records:
                dims = r.get("dimension_scores") or {}
                if dims:
                    best_dim = max(dims, key=lambda d: dims.get(d, 0))
                    worst_dim = min(dims, key=lambda d: dims.get(d, 0))
                    outcome = r.get("outcome") or {}
                    perf_val = next(
                        (v for k, v in outcome.items() if isinstance(v, (int, float)) and k != "logged_at"),
                        None
                    )
                    if perf_val is not None:
                        patterns.append({
                            "channel": r.get("channel"),
                            "score": r.get("score"),
                            "best_dim": best_dim,
                            "worst_dim": worst_dim,
                            "performed": "above" if perf_val > 0 else "below",
                        })

        return {
            "channels": channels,
            "total_scored": len(recent),
            "outcome_records": len(outcome_records),
            "patterns": patterns[:10],
        }

    def _build_prompt(self, data: dict, goal: dict | None) -> str:
        goal_line = ""
        if goal and not goal.get("archived"):
            goal_line = (
                f"Active goal: {goal.get('target_number')} {goal.get('metric')} "
                f"via {goal.get('primary_channel', 'any channel')} in {goal.get('timeline_days')} days. "
                f"Progress: {goal.get('current_progress', 0)}/{goal.get('target_number')}. "
                f"Primary channel: {goal.get('primary_channel')}."
            )

        channel_lines = []
        for ch in data.get("channels", []):
            channel_lines.append(
                f"  - {ch['channel']}: {ch['scored']} scored (avg {ch['avg_score']}), "
                f"{ch['high_performers']} high-performers, {ch['low_performers']} low-performers, "
                f"{ch['outcomes_logged']} outcomes logged"
            )

        pattern_lines = []
        for p in data.get("patterns", [])[:5]:
            pattern_lines.append(
                f"  - {p['channel']} score {p['score']}: strongest dim={p['best_dim']}, "
                f"weakest={p['worst_dim']}, performance={p['performed']}"
            )

        prompt = f"""You are Numi's GTM experiment strategist. Generate 5 ranked experiment suggestions for a B2B founder.

## Context
{goal_line if goal_line else "No active goal set."}

Total scored in last 30 days: {data['total_scored']}
Outcomes logged: {data['outcome_records']}

Channel breakdown:
{chr(10).join(channel_lines) if channel_lines else "  No channel data yet."}

Outcome patterns (dimension scores vs performance):
{chr(10).join(pattern_lines) if pattern_lines else "  Not enough outcome data for pattern analysis."}

## Your task
Generate exactly 5 experiment suggestions. Each must:
1. Be grounded in the data above (reference a specific observation)
2. Suggest something they haven't done OR haven't done well
3. Be actionable this week — not "improve your LinkedIn strategy" but "write a cold email with the subject line as a question, targeting fear of missing the Q2 window"
4. Have a clear hypothesis and projected impact

Prioritize: filling coverage gaps first, then improving weak channels, then exploring new angles on strong channels.

## Output format
Respond with ONLY valid JSON:
{{
  "suggestions": [
    {{
      "hypothesis": "Specific testable hypothesis (one sentence)",
      "content_type": "linkedin_post | cold_email | ad_copy | blog_post | outbound_dm",
      "channel": "linkedin | cold_email | ad_copy | outbound_dm | blog_post",
      "funnel_stage": "awareness | consideration | conversion",
      "target_emotion": "fear | aspiration | curiosity | social_proof | authority",
      "projected_impact": "high | medium | low",
      "rationale": "2-3 sentences explaining WHY this will work based on the data",
      "based_on": "The specific data point that drove this suggestion (e.g. 'Your 3 cold emails scored below 45 on historical dimension — fatigue is killing your open rates')"
    }}
  ]
}}"""
        return prompt
