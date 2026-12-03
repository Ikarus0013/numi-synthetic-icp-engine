"""
Weekly GTM Digest generator.

Pulls the past 7 days of history, computes stats, then uses Claude to write
a specific, data-driven narrative summary.
"""

import anthropic
import json
import re
import statistics
from datetime import datetime, timezone, timedelta

from ..storage.history import list_history
from ..storage.goal import load_goal, days_remaining


_MIN_PIECES = 3  # minimum scored pieces in 7 days to generate a digest


class DigestEngine:

    def generate(self) -> dict:
        """
        Generate a weekly digest from the past 7 days of history.
        Raises ValueError if not enough data.
        Returns the full digest dict.
        """
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=7)
        week_of = (now - timedelta(days=now.weekday())).date().isoformat()

        all_records, _ = list_history(limit=1000)

        def _parse_ts(r: dict) -> datetime | None:
            try:
                ts = r.get("timestamp", "")
                dt = datetime.fromisoformat(ts)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                return None

        week_records = [
            r for r in all_records
            if (ts := _parse_ts(r)) and ts >= cutoff
        ]

        if len(week_records) < _MIN_PIECES:
            raise ValueError(
                f"Not enough activity this week to generate a meaningful digest. "
                f"Need at least {_MIN_PIECES} scored pieces in the past 7 days "
                f"(found {len(week_records)})."
            )

        # ── Goal progress ─────────────────────────────────────────────────────
        goal = load_goal()
        goal_progress = self._build_goal_progress(goal)

        # ── Channel activity ──────────────────────────────────────────────────
        channel_activity = self._build_channel_activity(week_records)

        # ── Top / worst performer ─────────────────────────────────────────────
        scored_records = [r for r in week_records if isinstance(r.get("score"), (int, float))]
        scored_records.sort(key=lambda r: r.get("score", 0), reverse=True)

        top_performer = self._build_performer(scored_records[0]) if scored_records else None
        worst_performer = self._build_performer(scored_records[-1]) if len(scored_records) > 1 else None

        # ── Accuracy update ───────────────────────────────────────────────────
        accuracy_update = self._build_accuracy_update(all_records, week_records)

        # ── Experiment backlog preview (top 3 channel suggestions) ────────────
        experiment_backlog_preview = self._build_experiment_preview(week_records, goal)

        # ── Narrative (Claude) ────────────────────────────────────────────────
        narrative_markdown = self._generate_narrative(
            week_of=week_of,
            goal_progress=goal_progress,
            channel_activity=channel_activity,
            top_performer=top_performer,
            worst_performer=worst_performer,
            accuracy_update=accuracy_update,
            experiment_backlog_preview=experiment_backlog_preview,
            week_records=week_records,
        )

        # ── Suggested focus (extracted from narrative) ────────────────────────
        suggested_focus = self._extract_suggested_focus(narrative_markdown)

        return {
            "week_of": week_of,
            "goal_progress": goal_progress,
            "channel_activity": channel_activity,
            "top_performer": top_performer,
            "worst_performer": worst_performer,
            "accuracy_update": accuracy_update,
            "experiment_backlog_preview": experiment_backlog_preview,
            "suggested_focus": suggested_focus,
            "narrative_markdown": narrative_markdown,
            "generated_at": now.isoformat(),
            "reviewed_at": None,
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_goal_progress(self, goal: dict | None) -> dict:
        if not goal or goal.get("archived"):
            return {
                "metric": None,
                "current": None,
                "target": None,
                "pct_complete": None,
                "on_track": None,
                "days_remaining": None,
            }
        target = goal.get("target_number") or 1
        current = goal.get("current_progress") or 0
        pct = round((current / target) * 100, 1)
        remaining_days = days_remaining(goal)
        elapsed_days = goal.get("timeline_days", 30) - remaining_days
        expected_pct = round((elapsed_days / max(goal.get("timeline_days", 30), 1)) * 100, 1)
        on_track = pct >= expected_pct * 0.85  # within 15% of expected pace
        return {
            "metric": goal.get("metric"),
            "current": current,
            "target": target,
            "pct_complete": pct,
            "on_track": on_track,
            "days_remaining": remaining_days,
        }

    def _build_channel_activity(self, week_records: list[dict]) -> dict:
        by_channel: dict[str, list] = {}
        for r in week_records:
            ch = (r.get("channel") or "unknown").lower()
            by_channel.setdefault(ch, [])
            by_channel[ch].append(r)

        per_channel = []
        for ch, recs in sorted(by_channel.items()):
            scores = [r["score"] for r in recs if isinstance(r.get("score"), (int, float))]
            published = [r for r in recs if r.get("published")]
            with_outcome = [r for r in recs if r.get("outcome") is not None]

            avg_score = round(statistics.mean(scores), 1) if scores else None

            # Average performance metric from outcomes
            perf_vals = []
            for r in with_outcome:
                outcome = r.get("outcome") or {}
                for key in ("impressions", "clicks", "opens", "replies", "leads", "conversions", "views"):
                    v = outcome.get(key)
                    if isinstance(v, (int, float)):
                        perf_vals.append(v)
                        break
            avg_performance = round(statistics.mean(perf_vals), 1) if perf_vals else None

            accuracy = None
            if len(with_outcome) >= 3:
                correct = sum(
                    1 for r in with_outcome
                    if (r.get("score", 0) >= 60) == bool(r.get("outcome"))
                )
                accuracy = round(correct / len(with_outcome) * 100)

            per_channel.append({
                "channel": ch,
                "scored": len(recs),
                "published": len(published),
                "avg_score": avg_score,
                "avg_performance": avg_performance,
                "accuracy": accuracy,
            })

        return {"per_channel": per_channel}

    def _build_performer(self, record: dict) -> dict:
        outcome = record.get("outcome") or {}
        perf_label = None
        perf_value = None
        for key in ("impressions", "clicks", "opens", "replies", "leads", "conversions", "views"):
            v = outcome.get(key)
            if isinstance(v, (int, float)):
                perf_label = key
                perf_value = v
                break

        actual_performance = f"{perf_value} {perf_label}" if perf_label else None

        return {
            "content_snippet": (record.get("content_snippet") or "")[:120],
            "channel": record.get("channel"),
            "score": record.get("score"),
            "actual_performance": actual_performance,
            "dimension_scores": record.get("dimension_scores"),
        }

    def _build_accuracy_update(self, all_records: list[dict], week_records: list[dict]) -> dict:
        def _batting_average(records: list[dict]) -> float | None:
            with_outcome = [r for r in records if r.get("outcome") is not None]
            if len(with_outcome) < 3:
                return None
            correct = sum(
                1 for r in with_outcome
                if (r.get("score", 0) >= 60) == bool(r.get("outcome"))
            )
            return round(correct / len(with_outcome) * 100, 1)

        overall = _batting_average(all_records)

        # Prior week records
        now = datetime.now(timezone.utc)
        prior_start = now - timedelta(days=14)
        prior_end = now - timedelta(days=7)

        def _parse_ts(r: dict) -> datetime | None:
            try:
                ts = r.get("timestamp", "")
                dt = datetime.fromisoformat(ts)
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                return None

        prior_week = [r for r in all_records if (ts := _parse_ts(r)) and prior_start <= ts < prior_end]
        prior_ba = _batting_average(prior_week)
        current_ba = _batting_average(week_records)

        delta = None
        if current_ba is not None and prior_ba is not None:
            delta = round(current_ba - prior_ba, 1)

        # Most improved channel this week
        by_channel: dict[str, list] = {}
        for r in week_records:
            ch = (r.get("channel") or "unknown").lower()
            by_channel.setdefault(ch, [])
            by_channel[ch].append(r)

        best_ch = None
        best_ch_ba = -1.0
        for ch, recs in by_channel.items():
            ba = _batting_average(recs)
            if ba is not None and ba > best_ch_ba:
                best_ch_ba = ba
                best_ch = ch

        return {
            "overall_pct": overall,
            "this_week_pct": current_ba,
            "delta_from_last_week": delta,
            "most_improved_channel": best_ch,
        }

    def _build_experiment_preview(self, week_records: list[dict], goal: dict | None) -> list[dict]:
        """Build top 3 experiment suggestions based on weak channels/dimensions."""
        by_channel: dict[str, list] = {}
        for r in week_records:
            ch = (r.get("channel") or "unknown").lower()
            by_channel.setdefault(ch, [])
            by_channel[ch].append(r)

        suggestions = []
        for ch, recs in by_channel.items():
            scores = [r.get("score", 0) for r in recs if isinstance(r.get("score"), (int, float))]
            if not scores:
                continue
            avg = statistics.mean(scores)
            if avg < 65:
                # Find weakest dimension
                dim_totals: dict[str, list] = {}
                for r in recs:
                    for dim, val in (r.get("dimension_scores") or {}).items():
                        if isinstance(val, (int, float)):
                            dim_totals.setdefault(dim, [])
                            dim_totals[dim].append(val)
                if dim_totals:
                    weakest = min(dim_totals, key=lambda d: statistics.mean(dim_totals[d]))
                    suggestions.append({
                        "channel": ch,
                        "suggestion": f"Improve {weakest.replace('_', ' ')} on {ch} — avg score {round(avg, 1)}",
                        "avg_score": round(avg, 1),
                        "weakest_dimension": weakest,
                    })

        suggestions.sort(key=lambda x: x["avg_score"])
        return suggestions[:3]

    def _generate_narrative(self, *, week_of, goal_progress, channel_activity,
                             top_performer, worst_performer, accuracy_update,
                             experiment_backlog_preview, week_records) -> str:
        # Summarise data for the prompt
        gp = goal_progress
        goal_line = ""
        if gp.get("metric"):
            status = "on track" if gp.get("on_track") else "behind pace"
            goal_line = (
                f"Goal: {gp['current']}/{gp['target']} {gp['metric']} "
                f"({gp['pct_complete']}% complete, {gp['days_remaining']} days left, {status})."
            )

        channel_lines = []
        for ch in channel_activity.get("per_channel", []):
            channel_lines.append(
                f"  - {ch['channel']}: {ch['scored']} scored, {ch['published']} published, "
                f"avg score {ch['avg_score']}"
                + (f", accuracy {ch['accuracy']}%" if ch.get("accuracy") is not None else "")
            )

        top_line = ""
        if top_performer:
            top_line = (
                f"Top performer: \"{top_performer['content_snippet']}\" "
                f"(score {top_performer['score']}"
                + (f", {top_performer['actual_performance']}" if top_performer.get("actual_performance") else "")
                + ")"
            )

        worst_line = ""
        if worst_performer and worst_performer.get("score") != (top_performer or {}).get("score"):
            worst_line = (
                f"Lowest performer: \"{worst_performer['content_snippet']}\" "
                f"(score {worst_performer['score']}"
                + (f", {worst_performer['actual_performance']}" if worst_performer.get("actual_performance") else "")
                + ")"
            )

        acc = accuracy_update
        acc_line = ""
        if acc.get("overall_pct") is not None:
            acc_line = f"Prediction accuracy: {acc['overall_pct']}% overall"
            if acc.get("delta_from_last_week") is not None:
                sign = "+" if acc["delta_from_last_week"] >= 0 else ""
                acc_line += f" ({sign}{acc['delta_from_last_week']}% vs last week)"

        backlog_lines = []
        for exp in experiment_backlog_preview:
            backlog_lines.append(f"  - {exp['suggestion']}")

        prompt = f"""You are the GTM data analyst for a solo founder's B2B outreach operation.
Write a specific, data-driven weekly digest for the week of {week_of}.

## Data

{goal_line}

Channel activity this week:
{chr(10).join(channel_lines) if channel_lines else "  No channel activity."}

{top_line}
{worst_line}
{acc_line}

Experiment backlog:
{chr(10).join(backlog_lines) if backlog_lines else "  No suggestions."}

## Instructions

Write a concise weekly digest in markdown. It must be specific — reference actual numbers, actual content snippets, actual channels. No generic AI filler.

Structure:
1. **This Week** — 2-3 sentences. What happened. Be specific about channels, volumes, scores.
2. **Top Performer** — Name the exact piece (use the snippet). Why did it work? Reference its strongest dimension if known.
3. **The Miss** — Name the lowest performer. What went wrong? What would you change?
4. **Accuracy** — How accurate were predictions? What does the trend tell us?
5. **Focus for Next Week** — One specific, actionable thing. Concrete. Start with a verb.

Keep it under 300 words. Be direct — no hype, no filler. This is a founder reading 5 minutes on a Friday."""

        client = anthropic.Anthropic()
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text.strip()

    def _extract_suggested_focus(self, narrative: str) -> str:
        """Extract the 'Focus for Next Week' line from the narrative."""
        lines = narrative.split("\n")
        capture = False
        for line in lines:
            if "focus" in line.lower() and ("next week" in line.lower() or "##" in line):
                capture = True
                continue
            if capture and line.strip():
                return line.strip().lstrip("- ").strip()
        # Fallback: last non-empty line
        non_empty = [l.strip() for l in lines if l.strip()]
        return non_empty[-1] if non_empty else ""
