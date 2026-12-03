"""
FastAPI routes for the Numi Synthetic ICP Engine.

Endpoints:
  POST /score                                  - Score marketing copy against an ICP
  POST /generate                               - Generate a synthetic ICP persona from seed attributes
  POST /generate-variants                      - Generate 5 content variants from a brief, score & rank them
  GET  /health                                 - Health check

  Phase 3 - Self-Calibrating Feedback Loop:
  POST /campaigns                              - Register a campaign prediction for later calibration
  POST /campaigns/{campaign_id}/results        - Ingest real-world campaign results
  GET  /campaigns/{campaign_id}                - Get a campaign record
  GET  /campaigns/{campaign_id}/calibration    - Get calibration gap for a campaign
  GET  /calibration/dashboard                  - Aggregate calibration dashboard
  GET  /calibration/weights/{icp_id}           - Current calibrated weights for an ICP
  GET  /calibration/state/{icp_id}             - Full calibration state for an ICP

  Phase 4 - Multi-Channel Expansion & ICP Library:
  GET  /library/icps                           - List ICP library (presets + saved)
  GET  /library/icps/{icp_id}                  - Get a single library ICP
  POST /library/icps                           - Save an ICP to the library
  DELETE /library/icps/{icp_id}               - Delete a user-saved ICP
  POST /funnel                                 - Simulate a multi-touch sequence
  GET  /workspace/results                      - List shared simulation results
  POST /workspace/results                      - Save a result to the workspace
  GET  /workspace/results/{result_id}          - Get a single shared result
  DELETE /workspace/results/{result_id}        - Delete a shared result
  GET  /export/{icp_id}/hubspot                - Export ICP as HubSpot properties
  GET  /export/{icp_id}/outreach               - Export ICP as Outreach prospect fields
  GET  /export/{icp_id}/apollo                 - Export ICP as Apollo persona
"""

import anthropic
import json
import re
import asyncio
import threading
import time as _time
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from statistics import median
from datetime import datetime, timezone
from ..models.icp import ICPProfile
from ..models.scoring import ScoringRequest, ScoringResponse, PersonaGenerationRequest, RewriteRequest, RewriteResponse
from ..models.calibration import (
    CalibrationDashboard,
    CalibrationGap,
    CampaignRecord,
    CreateCampaignRequest,
    ICPCalibrationState,
    IngestResultRequest,
)
from ..models.funnel import FunnelSimulationRequest, FunnelSimulationResponse
from ..models.library import LibraryICP, LibraryListResponse, SaveICPRequest
from ..models.workspace import SharedResult, SaveResultRequest, WorkspaceSummary
from ..models.simulation import SimulationRequest, SimulationResponse
from ..engine.scorer import PoAScorer
from ..engine.simulation import SimulationEngine
from ..engine.generator import PersonaGenerator
from ..engine.calibration import CalibrationEngine
from ..engine.funnel import FunnelSimulator
from ..engine.rewriter import RewriteEngine
from ..engine.exports import to_hubspot_contact_properties, to_outreach_prospect_fields, to_apollo_persona
from ..storage.library import list_library, get_library_icp, save_to_library, delete_from_library
from ..storage.workspace import list_results, get_result, save_result, delete_result
from ..storage.user_icp import load_icp, save_icp as _save_icp
from ..storage.history import save_history_record, list_history, get_history_record, update_history_record
from ..storage.goal import load_goal, save_goal, days_remaining
from ..storage.digest import load_digest, save_digest, mark_reviewed, load_settings, save_settings
from ..engine.digest import DigestEngine
from ..storage.channel_weights import get_weights as get_channel_weights, load_all as load_all_channel_weights, load_channel
from ..engine.channel_calibration import run_calibration_update, analyze_channel_calibration, _MIN_RECORDS
from ..storage.experiments import list_experiments, save_experiments, update_experiment
from ..engine.experiments import ExperimentSuggestionEngine
from ..integrations import hubspot as hs
from ..integrations import linkedin as li
from ..storage.content_plan import (
    create_plan_item, list_plan, get_plan_item,
    update_plan_item, delete_plan_item, get_due_items,
)

router = APIRouter()
scorer = PoAScorer()
digest_engine = DigestEngine()
experiment_engine = ExperimentSuggestionEngine()
generator = PersonaGenerator()
simulation_engine = SimulationEngine()
calibration = CalibrationEngine()
funnel_simulator = FunnelSimulator()
rewriter = RewriteEngine()


# ── Prediction accuracy ──────────────────────────────────────────────────────

def _primary_metric(channel: str, outcome: dict):
    """Return (label, value) for the primary metric of this channel/outcome pair."""
    ch = channel.lower()
    if ch in ("linkedin", "outbound_dm"):
        v = outcome.get("impressions")
        return ("impressions", v)
    if ch == "cold_email":
        v = outcome.get("reply_rate")
        if v is None:
            v = outcome.get("open_rate")
            return ("open_rate", v)
        return ("reply_rate", v)
    if ch in ("ad_copy", "paid_ad"):
        v = outcome.get("conversions")
        if v is None:
            v = outcome.get("clicks")
            return ("clicks", v)
        return ("conversions", v)
    if ch == "blog_post":
        v = outcome.get("page_views")
        return ("page_views", v)
    # default
    v = outcome.get("impressions")
    if v is None:
        v = outcome.get("clicks")
        return ("clicks", v)
    return ("impressions", v)


@router.get("/accuracy")
def get_accuracy():
    """Compute prediction accuracy across all history records that have outcomes logged."""
    all_records, _ = list_history(has_outcomes=True, limit=1000, offset=0)

    # Group by channel
    by_channel: dict[str, list] = {}
    for rec in all_records:
        ch = (rec.get("channel") or "unknown").lower()
        by_channel.setdefault(ch, [])
        by_channel[ch].append(rec)

    channel_results = []
    total_correct = 0
    total_miss = 0
    best_channel = None
    best_ba = -1.0

    for ch, recs in by_channel.items():
        sample_size = len(recs)

        # Extract primary metric values
        labeled = []
        for rec in recs:
            outcome = rec.get("outcome") or {}
            label, val = _primary_metric(ch, outcome)
            labeled.append((rec, label, val))

        valid_vals = [v for (_, _, v) in labeled if v is not None]

        if sample_size < 3 or not valid_vals:
            channel_results.append({
                "channel": ch,
                "batting_average": None,
                "sample_size": sample_size,
                "below_threshold": True,
                "trend": None,
                "records": [],
            })
            continue

        med = median(valid_vals)

        records_out = []
        correct_count = 0
        miss_count = 0

        for rec, metric_label, metric_val in labeled:
            score = rec.get("score") or 0
            is_correct = None
            is_neutral = False

            if metric_val is not None:
                above_median = metric_val >= med
                if score > 65:
                    if above_median:
                        is_correct = True
                        correct_count += 1
                    else:
                        is_correct = False
                        miss_count += 1
                elif score < 55:
                    if not above_median:
                        is_correct = True
                        correct_count += 1
                    else:
                        is_correct = False
                        miss_count += 1
                else:
                    is_neutral = True
            else:
                is_neutral = True

            content = rec.get("content_snippet") or rec.get("full_content") or ""
            records_out.append({
                "id": rec.get("id"),
                "timestamp": rec.get("timestamp"),
                "channel": ch,
                "content_snippet": content[:80],
                "score": score,
                "outcome_metric_label": metric_label,
                "outcome_metric_value": metric_val,
                "median_for_channel": med,
                "is_correct": is_correct,
                "is_neutral": is_neutral,
            })

        denom = correct_count + miss_count
        batting_average = round((correct_count / denom) * 100, 1) if denom > 0 else None

        # Trend: compare recent half vs earlier half (needs 6+ records)
        trend = None
        if len(records_out) >= 6:
            mid = len(records_out) // 2
            def half_ba(half):
                c = sum(1 for r in half if r["is_correct"] is True)
                m = sum(1 for r in half if r["is_correct"] is False)
                d = c + m
                return (c / d * 100) if d > 0 else None
            earlier_ba = half_ba(records_out[:mid])
            recent_ba  = half_ba(records_out[mid:])
            if earlier_ba is not None and recent_ba is not None:
                diff = recent_ba - earlier_ba
                if diff > 5:
                    trend = "up"
                elif diff < -5:
                    trend = "down"
                else:
                    trend = "flat"

        total_correct += correct_count
        total_miss    += miss_count

        if batting_average is not None and batting_average > best_ba:
            best_ba = batting_average
            best_channel = ch

        channel_results.append({
            "channel": ch,
            "batting_average": batting_average,
            "sample_size": sample_size,
            "below_threshold": False,
            "trend": trend,
            "records": records_out,
        })

    total_denom = total_correct + total_miss
    overall_ba = round((total_correct / total_denom) * 100, 1) if total_denom > 0 else None

    # M17: attach calibration callout per channel
    all_chan_weights = load_all_channel_weights()
    from ..engine.channel_calibration import CHANNEL_PRIORS, DEFAULT_PRIOR
    calibration_callouts = {}
    for ch_entry in channel_results:
        ch = ch_entry["channel"]
        cw = all_chan_weights.get(ch)
        prior = CHANNEL_PRIORS.get(ch, DEFAULT_PRIOR)
        if cw and cw.get("records_used", 0) >= _MIN_RECORDS:
            w = cw["weights"]
            top_dim = max(w, key=lambda d: w[d])
            top_pct = round(w[top_dim] * 100)
            prior_pct = round(prior.get(top_dim, 0.25) * 100)
            calibration_callouts[ch] = {
                "active": True,
                "records_used": cw["records_used"],
                "top_dimension": top_dim,
                "top_dimension_weight": top_pct,
                "top_dimension_prior": prior_pct,
                "updated_at": cw.get("updated_at"),
                "message": (
                    f"Your {ch} scores weight {top_dim} {top_pct}% — "
                    f"{'adjusted from' if top_pct != prior_pct else 'unchanged from'} "
                    f"{prior_pct}% default based on {cw['records_used']} outcome records."
                ),
            }
        else:
            records_with_outcome = len([r for r in channel_results if r.get("channel") == ch])
            calibration_callouts[ch] = {
                "active": False,
                "records_used": cw.get("records_used", 0) if cw else 0,
                "message": f"Using default weights for {ch}. Log {_MIN_RECORDS} outcomes to enable auto-calibration.",
            }

    return {
        "channels": channel_results,
        "overall_batting_average": overall_ba,
        "most_accurate_channel": best_channel,
        "total_sample_size": sum(len(r["records"]) for r in channel_results if not r["below_threshold"]),
        "calibration_callouts": calibration_callouts,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


# ── Core scoring + generation ────────────────────────────────────────────────

@router.get("/health")
def health():
    return {"status": "ok", "service": "numi-icp-engine"}


@router.get("/icp", response_model=ICPProfile)
def get_user_icp():
    """
    Get the saved user ICP profile.

    Returns 404 if no ICP has been defined yet. Use POST /icp to save one.
    """
    profile = load_icp()
    if profile is None:
        raise HTTPException(status_code=404, detail="No ICP profile saved yet. Use POST /icp to define one.")
    return profile


@router.post("/icp", response_model=ICPProfile)
def set_user_icp(profile: ICPProfile):
    """
    Save the user's primary ICP profile.

    This profile persists across sessions and is auto-injected into scoring
    when the user hasn't provided a manual override.
    """
    try:
        return _save_icp(profile)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/score", response_model=ScoringResponse)
def score_copy(request: ScoringRequest):
    """
    Score marketing copy against an ICP profile.

    Returns a PoA score (0-100%) with per-dimension breakdown and
    plain-language explanation of why the score was assigned.

    If the ICP has calibration history (set `icp.id`), the engine will
    automatically apply calibrated dimension weights to improve accuracy.

    Every score is automatically saved to history.
    """
    try:
        # Apply calibrated weights: channel-level calibrated weights take priority
        # over ICP-level weights (M17 > M06 calibration system)
        channel = request.channel or "cold_email"
        calibrated_weights = get_channel_weights(channel)
        if calibrated_weights is None and request.icp.id:
            calibrated_weights = calibration.get_weights(request.icp.id)

        # Inject active GTM goal into the scoring context if one is set
        goal = load_goal()
        if goal and not goal.get("archived"):
            remaining = days_remaining(goal)
            goal_ctx = (
                f"User's current GTM goal: {goal.get('target_number')} {goal.get('metric')} "
                f"via {goal.get('primary_channel', 'any channel')} in {goal.get('timeline_days')} days. "
                f"Current progress: {goal.get('current_progress', 0)} of {goal.get('target_number')}. "
                f"{remaining} days remaining. "
                "Frame your verdict and improvements in terms of how this content contributes to or misses this goal."
            )
            if request.context:
                request = request.model_copy(update={"context": goal_ctx + "\n\n" + request.context})
            else:
                request = request.model_copy(update={"context": goal_ctx})

        result = scorer.score(request, calibrated_weights=calibrated_weights)

        # Auto-save to history
        dimension_scores = {k: v.score for k, v in result.dimensions.items()}
        saved = save_history_record(
            channel=request.channel or "unknown",
            full_content=request.content,
            icp_snapshot=request.icp.model_dump(),
            score=result.poa_score,
            dimension_scores=dimension_scores,
            verdict=result.overall_explanation,
        )
        result = result.model_copy(update={"history_record_id": saved["id"]})

        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/simulate", response_model=SimulationResponse)
def simulate_copy(request: SimulationRequest):
    """
    Multi-agent buying decision simulation (MiroFish-style).

    Spawns N synthetic buyer agents — each a contextual variant of the base ICP —
    that independently evaluate the content and vote yes/no/maybe. The aggregate
    vote distribution becomes a statistically grounded Probability of Action (PoA)
    with a confidence interval.

    This is more rigorous than single-call scoring: it captures within-cohort variance
    and shows the split signal (how polarizing the content is for this persona type).

    **Peec AI integration:** set `peec_context` to inject live AI search visibility data
    from Peec's MCP server. Each agent's simulation is enriched with what they've seen
    about the brand in ChatGPT/Perplexity/Gemini, producing an AI-search-aware PoA.

    Recommended: n_agents=31 (default, statistically robust). Use 11–15 for quick checks.
    """
    try:
        return simulation_engine.simulate(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/history")
def get_history(
    channel: str | None = Query(default=None, description="Filter by channel: linkedin, cold_email, ad_copy, blog_post, sms, cold_call_script, etc."),
    has_outcomes: bool | None = Query(default=None, description="Filter by outcome presence: true = only records with outcomes, false = only without"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """
    Get score history, sorted newest-first.

    Optional `?channel=` and `?has_outcomes=` filters. Paginate with `limit` and `offset`.
    Returns `{ records, total, limit, offset }`.
    """
    records, total = list_history(channel=channel, has_outcomes=has_outcomes, limit=limit, offset=offset)
    return {"records": records, "total": total, "limit": limit, "offset": offset}


@router.post("/history/{record_id}/outcome")
def log_outcome(record_id: str, outcome: dict):
    """Log real-world outcome data for a history record."""
    outcome["logged_at"] = datetime.now(timezone.utc).isoformat()
    outcome["source"] = "manual"
    updated = update_history_record(record_id, {"outcome": outcome, "published": True})
    if updated is None:
        raise HTTPException(status_code=404, detail=f"History record '{record_id}' not found")

    # Auto-trigger calibration when this channel crosses the 5-record threshold
    channel = updated.get("channel", "")
    if channel:
        ch_records, _ = list_history(channel=channel, has_outcomes=True, limit=100)
        if len(ch_records) >= _MIN_RECORDS:
            try:
                run_calibration_update()
            except Exception:
                pass

    # Auto-refresh experiment suggestions when new outcome data arrives
    try:
        all_outcome_records, _ = list_history(has_outcomes=True, limit=5)
        if len(all_outcome_records) >= 3:
            suggestions = experiment_engine.suggest()
            save_experiments(suggestions)
    except Exception:
        pass

    return updated


@router.get("/history/{record_id}")
def get_history_item(record_id: str):
    """Get a single history record by id."""
    record = get_history_record(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"History record '{record_id}' not found")
    return record


@router.get("/goal")
def get_goal():
    """Get the current active GTM goal. Returns null if not set."""
    goal = load_goal()
    if goal is None:
        return {"goal": None}
    remaining = days_remaining(goal)
    return {"goal": {**goal, "days_remaining": remaining}}


@router.post("/goal")
def set_goal(goal: dict):
    """
    Save or update the GTM goal.

    Required fields: metric, target_number, timeline_days, primary_channel.
    Optional: secondary_channels, current_progress, notes, timeline_start_date.

    If timeline_start_date is not provided, it defaults to today.
    """
    from datetime import date
    goal.setdefault("timeline_start_date", date.today().isoformat())
    goal.setdefault("current_progress", 0)
    goal.setdefault("secondary_channels", [])
    goal.setdefault("notes", "")
    goal.setdefault("archived", False)
    saved = save_goal(goal)
    remaining = days_remaining(saved)
    return {"goal": {**saved, "days_remaining": remaining}}


@router.patch("/goal/progress")
def update_goal_progress(body: dict):
    """Increment or set goal current_progress. Body: { progress: int }."""
    goal = load_goal()
    if goal is None:
        raise HTTPException(status_code=404, detail="No goal set. Use POST /goal first.")
    goal["current_progress"] = body.get("progress", goal.get("current_progress", 0))
    saved = save_goal(goal)
    remaining = days_remaining(saved)
    return {"goal": {**saved, "days_remaining": remaining}}


@router.post("/goal/archive")
def archive_goal():
    """Mark the current goal as complete/archived. Keeps history."""
    goal = load_goal()
    if goal is None:
        raise HTTPException(status_code=404, detail="No goal set.")
    goal["archived"] = True
    saved = save_goal(goal)
    return {"goal": saved, "message": "Goal archived. Set a new goal when ready."}


@router.post("/rewrites", response_model=RewriteResponse)
def suggest_rewrites(request: RewriteRequest):
    """
    Generate pre-scored rewrite suggestions that fix the weakest dimension.

    Identifies the lowest-scoring dimension from the original score result,
    generates 2 alternative rewrites targeting that dimension, then auto-scores
    each one before returning.

    Returns rewrites with: rewritten content, new score, delta vs. original,
    and a one-line rationale explaining the change.

    If all rewrites score lower than the original, `all_lower` is set to true
    (surfaced as an A/B testing message in the UI).
    """
    try:
        return rewriter.suggest(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/generate", response_model=ICPProfile)
def generate_persona(request: PersonaGenerationRequest):
    """
    Generate a fully-specified synthetic ICP persona from seed attributes.

    Useful for creating ICPs to test copy against when you don't have
    a precise profile defined yet.
    """
    try:
        return generator.generate(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Phase 3: Campaign registration ───────────────────────────────────────────

@router.post("/campaigns", response_model=CampaignRecord, status_code=201)
def create_campaign(request: CreateCampaignRequest):
    """
    Register a campaign prediction before the campaign launches.

    Call this right after `/score` to save the prediction so you can
    later compare it against real-world results via
    `POST /campaigns/{campaign_id}/results`.

    The `icp_id` must match the `id` field on the ICPProfile you scored
    against - this is what links predictions to calibration.
    """
    try:
        return calibration.create_campaign(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/campaigns/{campaign_id}", response_model=CampaignRecord)
def get_campaign(campaign_id: str):
    """Get a campaign prediction record by ID."""
    record = calibration.get_campaign(campaign_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found")
    return record


# ── Phase 3: Result ingestion + gap analysis ──────────────────────────────────

@router.post("/campaigns/{campaign_id}/results", response_model=CalibrationGap)
def ingest_results(campaign_id: str, request: IngestResultRequest):
    """
    Ingest real-world campaign performance data and compute calibration gap.

    **Data privacy:** Only aggregate metrics are accepted - no PII.
    All fields represent totals across the full campaign send.

    Returns the calibration gap analysis:
    - `predicted_poa`: PoA score predicted before launch
    - `actual_conversion_rate`: real conversion rate (normalised 0-100)
    - `gap`: predicted minus actual (positive = over-predicted)
    - `gap_label`: "Accurate", "Over-predicted", or "Under-predicted"

    The ICP's dimension weights are automatically updated when enough
    data is present, improving future prediction accuracy.
    """
    try:
        return calibration.ingest_result(campaign_id, request)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/campaigns/{campaign_id}/calibration", response_model=CalibrationGap)
def get_campaign_calibration(campaign_id: str):
    """
    Get the calibration gap for a campaign that already has results ingested.
    """
    from ..storage.store import load_list
    campaigns = load_list("campaigns.json")
    record_data = next((c for c in campaigns if c["campaign_id"] == campaign_id), None)
    if record_data is None:
        raise HTTPException(status_code=404, detail=f"Campaign '{campaign_id}' not found")

    results = load_list("results.json")
    result_data = next((r for r in results if r["campaign_id"] == campaign_id), None)
    if result_data is None:
        raise HTTPException(
            status_code=404,
            detail=f"No results ingested yet for campaign '{campaign_id}'. "
                   f"Use POST /campaigns/{campaign_id}/results first."
        )

    from ..models.calibration import CampaignRecord as CR, IngestResultRequest as IRR
    record = CR(**record_data)
    actual_rate = (result_data["conversions"] / result_data["impressions"]) * 100.0
    gap = record.predicted_poa - actual_rate
    weights = calibration.get_weights(record.icp_id)
    dim_contributions = {
        dim: round(record.dimension_scores.get(dim, 0.0) * weight, 2)
        for dim, weight in weights.items()
    }

    return CalibrationGap(
        campaign_id=campaign_id,
        icp_id=record.icp_id,
        icp_name=record.icp_name,
        predicted_poa=round(record.predicted_poa, 2),
        actual_conversion_rate=round(actual_rate, 2),
        gap=round(gap, 2),
        gap_label=(
            "Accurate" if abs(gap) <= 5.0
            else ("Over-predicted" if gap > 0 else "Under-predicted")
        ),
        dimension_contributions=dim_contributions,
    )


# ── Phase 3: Calibration state + dashboard ────────────────────────────────────

@router.get("/calibration/dashboard", response_model=CalibrationDashboard)
def get_dashboard():
    """
    Aggregate calibration dashboard.

    Shows all campaigns with their prediction vs. actual results,
    overall mean absolute error, and per-ICP calibration states.
    """
    try:
        return calibration.get_dashboard()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/calibration/weights/{icp_id}")
def get_weights(icp_id: str):
    """
    Get current calibrated dimension weights for an ICP.

    Returns default weights if no calibration data exists yet.
    """
    weights = calibration.get_weights(icp_id)
    state = calibration.get_calibration_state(icp_id)
    return {
        "icp_id": icp_id,
        "dimension_weights": weights,
        "is_calibrated": state is not None,
        "calibration_count": state.calibration_count if state else 0,
        "mean_absolute_error": state.mean_absolute_error if state else None,
    }


@router.get("/calibration/state/{icp_id}", response_model=ICPCalibrationState)
def get_calibration_state(icp_id: str):
    """
    Full calibration state for an ICP, including accuracy history.
    """
    state = calibration.get_calibration_state(icp_id)
    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"No calibration data found for ICP '{icp_id}'. "
                   f"Ingest at least one campaign result first."
        )
    return state


# ── M17: Channel-level auto-calibration ──────────────────────────────────────

@router.post("/calibration/update")
def update_channel_calibration():
    """
    M17 — Run channel-level dimension weight calibration.

    Analyzes all channels with ≥5 outcome records using Spearman rank
    correlation between dimension scores and actual performance.
    Updates weights in data/channel_weights.json and returns a summary.
    """
    try:
        result = run_calibration_update()
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Calibration update failed: {str(e)}")


@router.get("/calibration/channel-weights")
def get_all_channel_weights():
    """
    Return current calibrated dimension weights for all channels,
    with prior baseline, weight history, and calibration metadata.
    """
    from ..engine.channel_calibration import CHANNEL_PRIORS, DEFAULT_PRIOR
    all_weights = load_all_channel_weights()

    response = {}
    all_channels = set(list(CHANNEL_PRIORS.keys()) + list(all_weights.keys()))
    for ch in sorted(all_channels):
        entry = all_weights.get(ch)
        prior = CHANNEL_PRIORS.get(ch, DEFAULT_PRIOR)
        if entry:
            response[ch] = {
                "weights": entry["weights"],
                "prior": prior,
                "records_used": entry.get("records_used", 0),
                "updated_at": entry.get("updated_at"),
                "correlations": entry.get("correlations"),
                "calibrated": True,
                "history": entry.get("history", [])[-5:],
            }
        else:
            response[ch] = {
                "weights": prior,
                "prior": prior,
                "records_used": 0,
                "updated_at": None,
                "correlations": None,
                "calibrated": False,
                "history": [],
            }

    return response


@router.get("/calibration/channel-weights/{channel}")
def get_channel_calibration(channel: str):
    """Get calibration state for a specific channel."""
    from ..engine.channel_calibration import CHANNEL_PRIORS, DEFAULT_PRIOR
    entry = load_channel(channel)
    prior = CHANNEL_PRIORS.get(channel, DEFAULT_PRIOR)
    if entry:
        return {
            "channel": channel,
            "weights": entry["weights"],
            "prior": prior,
            "records_used": entry.get("records_used", 0),
            "updated_at": entry.get("updated_at"),
            "correlations": entry.get("correlations"),
            "calibrated": True,
            "history": entry.get("history", []),
        }
    return {
        "channel": channel,
        "weights": prior,
        "prior": prior,
        "records_used": 0,
        "updated_at": None,
        "correlations": None,
        "calibrated": False,
        "history": [],
    }


# ── Phase 4: ICP Library ──────────────────────────────────────────────────────

@router.get("/library/icps", response_model=LibraryListResponse)
def list_icps(
    vertical: str | None = Query(default=None, description="Filter by vertical: saas, ecommerce, b2b_enterprise, developer_tools, custom"),
    tags: str | None = Query(default=None, description="Comma-separated tag filter"),
):
    """
    List ICP library - includes Numi presets and team-saved ICPs.

    Filter by `vertical` (saas, ecommerce, b2b_enterprise, developer_tools, custom)
    or `tags` (comma-separated).
    """
    tag_list = [t.strip() for t in tags.split(",")] if tags else None
    icps = list_library(vertical=vertical, tags=tag_list)
    return LibraryListResponse(icps=icps, total=len(icps))


@router.get("/library/icps/{icp_id}", response_model=LibraryICP)
def get_icp(icp_id: str):
    """Get a single ICP from the library by ID."""
    icp = get_library_icp(icp_id)
    if icp is None:
        raise HTTPException(status_code=404, detail=f"ICP '{icp_id}' not found in library")
    return icp


@router.post("/library/icps", response_model=LibraryICP, status_code=201)
def save_icp(request: SaveICPRequest):
    """Save an ICP profile to the shared team library."""
    try:
        return save_to_library(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/library/icps/{icp_id}")
def delete_icp(icp_id: str):
    """Delete a user-saved ICP. Cannot delete Numi presets."""
    success = delete_from_library(icp_id)
    if not success:
        raise HTTPException(
            status_code=404,
            detail=f"ICP '{icp_id}' not found or is a preset (presets cannot be deleted)"
        )
    return {"deleted": icp_id}


# ── Phase 4: Funnel simulation ────────────────────────────────────────────────

@router.post("/funnel", response_model=FunnelSimulationResponse)
def simulate_funnel(request: FunnelSimulationRequest):
    """
    Simulate a multi-touch outbound sequence against an ICP.

    Scores each touch individually, applies sequence fatigue penalties,
    and produces cumulative conversion probability and sequence-level insights.

    Supports up to 10 touches across any channel mix (email, LinkedIn, paid_ad,
    landing_page, sms, cold_call_script).
    """
    try:
        return funnel_simulator.simulate(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ── Phase 4: Workspace sharing ────────────────────────────────────────────────

@router.get("/workspace/results", response_model=list[SharedResult])
def get_workspace_results():
    """List all shared simulation results in the workspace."""
    return list_results()


@router.post("/workspace/results", response_model=SharedResult, status_code=201)
def create_workspace_result(request: SaveResultRequest):
    """Save a simulation result to the shared workspace."""
    try:
        return save_result(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/workspace/results/{result_id}", response_model=SharedResult)
def get_workspace_result(result_id: str):
    """Get a single shared result by ID."""
    result = get_result(result_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Result '{result_id}' not found")
    return result


@router.delete("/workspace/results/{result_id}")
def delete_workspace_result(result_id: str):
    """Delete a shared result from the workspace."""
    success = delete_result(result_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Result '{result_id}' not found")
    return {"deleted": result_id}


@router.get("/workspace/summary", response_model=WorkspaceSummary)
def get_workspace_summary():
    """Get a summary of the workspace state."""
    from ..storage.library import list_library as _list_library
    saved_icps = [i for i in _list_library() if not i.is_preset]
    results = list_results()
    return WorkspaceSummary(
        shared_icps_count=len(saved_icps),
        shared_results_count=len(results),
        recent_results=results[:5],
    )


# ── Phase 4: Integration exports ──────────────────────────────────────────────

@router.get("/portfolio/data")
def get_portfolio():
    """
    Channel portfolio aggregation.

    Returns per-channel stats for all channels active in the past 30 days:
    - pieces_scored, pieces_published, avg_score, score_trend
    - outcome_coverage, accuracy (only when 3+ outcomes logged)
    - last_activity timestamp
    - quiet_channels: channels in the active goal but silent for 14+ days
    """
    from datetime import datetime, timezone, timedelta
    import statistics

    records = _load_all_history()
    now = datetime.now(timezone.utc)
    cutoff_30d = now - timedelta(days=30)
    cutoff_60d = now - timedelta(days=60)

    def parse_ts(r: dict):
        try:
            ts = r.get("timestamp", "")
            dt = datetime.fromisoformat(ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except (ValueError, TypeError):
            return None

    recent = [r for r in records if (ts := parse_ts(r)) and ts >= cutoff_30d]
    prior  = [r for r in records if (ts := parse_ts(r)) and cutoff_60d <= ts < cutoff_30d]

    channels_seen = {r["channel"] for r in recent if r.get("channel")}

    channel_stats = []
    for ch in sorted(channels_seen):
        ch_recent = [r for r in recent if r.get("channel") == ch]
        ch_prior  = [r for r in prior  if r.get("channel") == ch]

        scores_recent = [r["score"] for r in ch_recent if isinstance(r.get("score"), (int, float))]
        scores_prior  = [r["score"] for r in ch_prior  if isinstance(r.get("score"), (int, float))]

        avg_score = round(statistics.mean(scores_recent), 1) if scores_recent else None
        avg_prior = round(statistics.mean(scores_prior), 1)  if scores_prior  else None

        if avg_score is not None and avg_prior is not None:
            trend = round(avg_score - avg_prior, 1)
        else:
            trend = None

        published  = [r for r in ch_recent if r.get("published")]
        with_outcome = [r for r in ch_recent if r.get("outcome") is not None]
        outcome_coverage = round(len(with_outcome) / len(published) * 100) if published else 0

        accuracy = None
        if len(with_outcome) >= 3:
            correct = sum(
                1 for r in with_outcome
                if (r.get("score", 0) >= 60) == bool(r.get("outcome"))
            )
            accuracy = round(correct / len(with_outcome) * 100)

        timestamps = [parse_ts(r) for r in ch_recent]
        timestamps = [t for t in timestamps if t]
        last_activity = max(timestamps).isoformat() if timestamps else None
        days_since = (now - max(timestamps)).days if timestamps else None

        channel_stats.append({
            "channel": ch,
            "pieces_scored": len(ch_recent),
            "pieces_published": len(published),
            "avg_score": avg_score,
            "avg_score_prior": avg_prior,
            "score_trend": trend,
            "outcome_coverage": outcome_coverage,
            "accuracy": accuracy,
            "last_activity": last_activity,
            "days_since_activity": days_since,
        })

    channel_stats.sort(key=lambda x: x["pieces_scored"], reverse=True)

    goal = load_goal()
    quiet_channels = []
    if goal and not goal.get("archived"):
        goal_channels = [goal.get("primary_channel")] + goal.get("secondary_channels", [])
        goal_channels = [c for c in goal_channels if c]
        for gc in goal_channels:
            stat = next((s for s in channel_stats if s["channel"] == gc), None)
            if stat is None or (stat.get("days_since_activity") or 99) >= 14:
                days = stat["days_since_activity"] if stat else None
                quiet_channels.append({"channel": gc, "days_since_activity": days})

    return {
        "channels": channel_stats,
        "quiet_channels": quiet_channels,
        "generated_at": now.isoformat(),
    }


def _load_all_history() -> list[dict]:
    from ..storage.history import _load_raw
    return _load_raw()


@router.get("/export/{icp_id}/hubspot")
def export_hubspot(icp_id: str):
    """
    Export an ICP as HubSpot custom contact properties.

    Returns a JSON payload of property key-value pairs ready to use
    with the HubSpot Contacts API or for CSV import.
    """
    icp_entry = get_library_icp(icp_id)
    if icp_entry is None:
        raise HTTPException(status_code=404, detail=f"ICP '{icp_id}' not found")
    return {
        "format": "hubspot",
        "icp_id": icp_id,
        "icp_name": icp_entry.profile.name,
        "properties": to_hubspot_contact_properties(icp_entry.profile),
    }


@router.get("/export/{icp_id}/outreach")
def export_outreach(icp_id: str, result_id: str | None = Query(default=None)):
    """
    Export an ICP as Outreach custom prospect fields.

    Optionally include a `result_id` to embed PoA score data into
    the Outreach fields for sequence personalization.
    """
    icp_entry = get_library_icp(icp_id)
    if icp_entry is None:
        raise HTTPException(status_code=404, detail=f"ICP '{icp_id}' not found")

    poa_result = None
    if result_id:
        saved = get_result(result_id)
        if saved:
            poa_result = saved.result

    return {
        "format": "outreach",
        "icp_id": icp_id,
        "icp_name": icp_entry.profile.name,
        **to_outreach_prospect_fields(icp_entry.profile, poa_result),
    }


@router.get("/export/{icp_id}/apollo")
def export_apollo(icp_id: str):
    """
    Export an ICP as an Apollo persona definition.

    Returns targeting parameters (job titles, seniority, industry, headcount)
    and personalization context for Apollo sequence variables.
    """
    icp_entry = get_library_icp(icp_id)
    if icp_entry is None:
        raise HTTPException(status_code=404, detail=f"ICP '{icp_id}' not found")
    return {
        "format": "apollo",
        "icp_id": icp_id,
        **to_apollo_persona(icp_entry.profile),
    }


# ── M07: Variant Generator ────────────────────────────────────────────────────

class ContentBrief(BaseModel):
    core_message: str
    target_emotion: str
    channel: str
    content_type: str
    word_count_target: int = 150
    context_notes: str | None = None


class GenerateVariantsRequest(BaseModel):
    brief: ContentBrief
    icp: ICPProfile


@router.post("/generate-variants")
def generate_variants(request: GenerateVariantsRequest):
    """
    Generate 5 content variants from a brief, score each against the ICP, and rank them.

    The 5 angles are: fear-based, aspiration-based, curiosity-gap, social-proof, contrarian-take.
    Returns all 5 variants sorted by poa_score descending, with is_top3 flag on each.
    """
    brief = request.brief
    icp_profile = request.icp

    # Build goal context if a goal is set
    goal_ctx = ""
    goal = load_goal()
    if goal and not goal.get("archived"):
        remaining = days_remaining(goal)
        goal_ctx = (
            f"\n\nUser's current GTM goal: {goal.get('target_number')} {goal.get('metric')} "
            f"via {goal.get('primary_channel', 'any channel')} in {goal.get('timeline_days')} days. "
            f"Current progress: {goal.get('current_progress', 0)} of {goal.get('target_number')}. "
            f"{remaining} days remaining. Align variant content with this goal."
        )

    # Build ICP summary for prompt
    icp_summary = f"Name: {icp_profile.name}"
    if icp_profile.environmental:
        env = icp_profile.environmental
        parts = []
        if env.role: parts.append(f"Role: {env.role}")
        if env.industry: parts.append(f"Industry: {env.industry}")
        if env.team_size: parts.append(f"Team size: {env.team_size}")
        if env.load_level: parts.append(f"Load level: {env.load_level}")
        if parts:
            icp_summary += " | " + " | ".join(parts)
    if icp_profile.psychographic:
        psych = icp_profile.psychographic
        if psych.core_fears:
            icp_summary += f"\nCore fears: {', '.join(psych.core_fears[:3])}"
        if psych.primary_ambitions:
            icp_summary += f"\nAmbitions: {', '.join(psych.primary_ambitions[:3])}"
        if psych.pain_points:
            icp_summary += f"\nPain points: {', '.join(psych.pain_points[:3])}"
    if icp_profile.semantic:
        sem = icp_profile.semantic
        if sem.tribal_vocabulary:
            icp_summary += f"\nVocabulary they trust: {', '.join(sem.tribal_vocabulary[:5])}"
        if sem.jargon_to_avoid:
            icp_summary += f"\nJargon to avoid: {', '.join(sem.jargon_to_avoid[:3])}"
        if sem.preferred_communication_style:
            icp_summary += f"\nComm style: {sem.preferred_communication_style}"

    content_type_labels = {
        "linkedin": "LinkedIn Post",
        "cold_email": "Cold Email",
        "ad_copy": "Ad Headline / Ad Copy",
        "blog_post": "Blog Intro",
    }
    channel_label = content_type_labels.get(brief.channel, brief.channel)

    prompt = f"""You are a senior B2B copywriter. Generate exactly 5 distinct content variants based on the brief and ICP below.

## Brief
- Core message: {brief.core_message}
- Target emotion: {brief.target_emotion}
- Channel / content type: {channel_label} ({brief.content_type})
- Word count target: ~{brief.word_count_target} words per variant
{f'- Context notes: {brief.context_notes}' if brief.context_notes else ''}

## ICP Context
{icp_summary}
{goal_ctx}

## Required angles (one variant each)
1. fear-based — lean into the ICP's core fears and the cost of inaction
2. aspiration-based — paint the transformed future state they want
3. curiosity-gap — open a knowledge gap that makes them want to read more
4. social-proof — use peer validation, credibility signals, or implied consensus
5. contrarian-take — challenge a common belief in the space with a provocative angle

## Rules
- Each variant must be self-contained, publish-ready copy (not a description or outline)
- Match the channel format exactly (e.g. LinkedIn posts should have hooks, line breaks, and a CTA)
- Honour the ICP vocabulary: use their trusted words, avoid their jargon-to-avoid
- Each variant must be clearly distinct — different angle, different opening, different framing
- Do NOT include any explanation outside the JSON

Respond with ONLY valid JSON in this exact structure:
{{
  "variants": [
    {{"angle": "fear", "content": "..."}},
    {{"angle": "aspiration", "content": "..."}},
    {{"angle": "curiosity-gap", "content": "..."}},
    {{"angle": "social-proof", "content": "..."}},
    {{"angle": "contrarian-take", "content": "..."}}
  ]
}}"""

    # Call Anthropic
    try:
        client = anthropic.Anthropic()
        message = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}],
        )
        raw_text = message.content[0].text.strip()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM call failed: {str(e)}")

    # Robust JSON parsing — strip markdown code fences if present
    clean_text = raw_text
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", clean_text)
    if fence_match:
        clean_text = fence_match.group(1).strip()

    try:
        parsed = json.loads(clean_text)
        raw_variants = parsed["variants"]
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to parse LLM response as JSON: {str(e)}. Raw response: {raw_text[:300]}"
        )

    # Score each variant
    scored = []
    for variant_item in raw_variants:
        angle = variant_item.get("angle", "unknown")
        content = variant_item.get("content", "")
        try:
            score_result = scorer.score(ScoringRequest(
                content=content,
                icp=icp_profile,
                channel=brief.channel,
            ))
            scored.append({
                "angle": angle,
                "content": content,
                "poa_score": score_result.poa_score,
                "poa_label": score_result.poa_label,
                "dimensions": {
                    dim_key: {"score": dim_val.score, "explanation": dim_val.explanation}
                    for dim_key, dim_val in (score_result.dimensions or {}).items()
                },
            })
        except Exception as score_err:
            # Include variant even if scoring fails, with 0 score
            scored.append({
                "angle": angle,
                "content": content,
                "poa_score": 0,
                "poa_label": "Unknown",
                "dimensions": {},
                "_score_error": str(score_err),
            })

    # Sort by poa_score descending
    scored.sort(key=lambda x: x["poa_score"], reverse=True)

    # Build rationale for each variant based on rank + top strength/weakness
    def build_rationale(item: dict, rank: int, is_top3: bool) -> str:
        label = item["poa_label"]
        angle = item["angle"].replace("-", " ")
        dims = item.get("dimensions", {})
        if dims:
            # Find best-scoring dimension
            best_dim = max(dims.items(), key=lambda kv: kv[1].get("score", 0))
            dim_name = best_dim[0].capitalize()
            dim_score = best_dim[1].get("score", 0)
            if is_top3:
                return f"Ranked #{rank}: {label} score — {angle} framing drives strong {dim_name} resonance ({dim_score})"
            else:
                worst_dim = min(dims.items(), key=lambda kv: kv[1].get("score", 0))
                w_name = worst_dim[0].capitalize()
                w_score = worst_dim[1].get("score", 0)
                return f"Ranked #{rank}: weaker {w_name} alignment ({w_score}) limits overall impact of the {angle} approach"
        else:
            return f"Ranked #{rank}: {label} — {angle} angle"

    output_variants = []
    for rank_idx, item in enumerate(scored):
        rank = rank_idx + 1
        is_top3 = rank <= 3
        output_variants.append({
            "rank": rank,
            "angle": item["angle"],
            "content": item["content"],
            "poa_score": item["poa_score"],
            "poa_label": item["poa_label"],
            "rationale": build_rationale(item, rank, is_top3),
            "dimensions": item.get("dimensions", {}),
            "is_top3": is_top3,
        })

    return {
        "variants": output_variants,
        "brief": brief.model_dump(),
        "channel": brief.channel,
    }


# ── M16: Experiment Backlog ───────────────────────────────────────────────────

@router.post("/experiments/suggest")
def suggest_experiments():
    """
    M16 — Generate 5 ranked experiment suggestions grounded in real data.
    Replaces current 'suggested' experiments in the backlog.
    """
    try:
        suggestions = experiment_engine.suggest()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Suggestion generation failed: {str(e)}")

    all_records = save_experiments(suggestions)
    suggested = [r for r in all_records if r.get("status") == "suggested"]
    return {"suggestions": suggested, "total": len(suggested)}


@router.get("/experiments")
def get_experiments(status: str | None = Query(default=None)):
    """List experiment backlog. Filter by status: suggested | dismissed | in_progress | done."""
    return {"experiments": list_experiments(status=status)}


@router.patch("/experiments/{exp_id}")
def update_exp(exp_id: str, body: dict):
    """Update an experiment: status, pinned, or any field."""
    allowed = {"status", "pinned", "hypothesis", "rationale", "notes"}
    updates = {k: v for k, v in body.items() if k in allowed}
    result = update_experiment(exp_id, updates)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Experiment '{exp_id}' not found.")
    return result


# ── M18: Weekly GTM Digest ────────────────────────────────────────────────────

@router.post("/digest/generate")
def generate_digest():
    """
    Generate the weekly GTM digest from the past 7 days of history.
    Requires at least 3 scored pieces in the past 7 days.
    Persists the result and returns it.
    """
    try:
        digest = digest_engine.generate()
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Digest generation failed: {str(e)}")
    save_digest(digest)
    return digest


@router.get("/digest/latest")
def get_latest_digest():
    """Return the most recently generated digest, or null if none exists."""
    digest = load_digest()
    if digest is None:
        return {"digest": None}
    return {"digest": digest}


@router.post("/digest/reviewed")
def mark_digest_reviewed():
    """Mark the current digest as reviewed."""
    ts = datetime.now(timezone.utc).isoformat()
    result = mark_reviewed(ts)
    if result is None:
        raise HTTPException(status_code=404, detail="No digest to mark as reviewed.")
    return {"reviewed_at": ts}


@router.get("/digest/settings")
def get_digest_settings():
    return load_settings()


@router.post("/digest/settings")
def update_digest_settings(body: dict):
    allowed = {"email", "send_friday", "send_hour"}
    settings = load_settings()
    for k, v in body.items():
        if k in allowed:
            settings[k] = v
    return save_settings(settings)


@router.post("/digest/send-test")
def send_test_digest():
    """Send the latest digest to the configured email address via SMTP."""
    import smtplib
    import os
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText

    settings = load_settings()
    to_email = settings.get("email")
    if not to_email:
        raise HTTPException(status_code=400, detail="No email configured. Save an email in digest settings first.")

    digest = load_digest()
    if not digest:
        raise HTTPException(status_code=404, detail="No digest found. Generate one first.")

    smtp_host = os.getenv("SMTP_HOST", "")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASS", "")

    if not smtp_host or not smtp_user:
        raise HTTPException(
            status_code=501,
            detail="SMTP not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS env vars."
        )

    narrative = digest.get("narrative_markdown", "")
    week_of = digest.get("week_of", "")
    subject = f"Numi Weekly Digest — Week of {week_of}"

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = smtp_user
    msg["To"] = to_email
    msg.attach(MIMEText(narrative, "plain"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, to_email, msg.as_string())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SMTP send failed: {str(e)}")

    return {"sent": True, "to": to_email, "subject": subject}


# ── M15: HubSpot Integration ──────────────────────────────────────────────────

@router.get("/auth/hubspot")
def hubspot_auth():
    """Redirect to HubSpot OAuth authorization page."""
    from fastapi.responses import RedirectResponse
    try:
        url = hs.get_authorization_url()
    except ValueError as e:
        raise HTTPException(status_code=501, detail=str(e))
    return RedirectResponse(url)


@router.get("/auth/hubspot/callback")
def hubspot_callback(code: str = Query(...), error: str | None = Query(default=None)):
    """Handle HubSpot OAuth callback. Exchanges code for tokens and stores them."""
    from fastapi.responses import HTMLResponse
    if error:
        return HTMLResponse(f"<h2>HubSpot authorization failed: {error}</h2>")
    try:
        token = hs.exchange_code(code)
        return HTMLResponse(
            "<h2>HubSpot connected successfully.</h2>"
            "<p>You can close this tab and return to Numi.</p>"
            "<script>window.opener && window.opener.postMessage('hubspot_connected', '*'); setTimeout(()=>window.close(),2000);</script>"
        )
    except Exception as e:
        return HTMLResponse(f"<h2>Token exchange failed: {e}</h2>")


@router.get("/integrations/hubspot/status")
def hubspot_status():
    """Return current HubSpot connection status."""
    return hs.get_connection_status()


@router.get("/integrations/hubspot/performance")
def hubspot_performance(days: int = Query(default=90)):
    """
    Import email performance data from HubSpot for the past N days.
    Matches records to Numi history and auto-populates outcomes.
    """
    try:
        email_records = hs.fetch_email_performance(days=days)
        matched = hs.match_and_update_history(email_records)
        return {
            "emails_fetched": len(email_records),
            "history_records_matched": matched,
            "emails": email_records,
        }
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"HubSpot import failed: {str(e)}")


@router.post("/integrations/hubspot/enroll")
def hubspot_enroll(body: dict):
    """
    Enroll contacts from a HubSpot contact list into a sequence.

    Body: { "contact_list_id": "...", "sequence_id": "..." }
    """
    contact_list_id = body.get("contact_list_id")
    sequence_id = body.get("sequence_id")
    if not contact_list_id or not sequence_id:
        raise HTTPException(status_code=400, detail="contact_list_id and sequence_id required.")
    try:
        result = hs.enroll_contacts(contact_list_id, sequence_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Enrollment failed: {str(e)}")


@router.post("/integrations/hubspot/sync")
def hubspot_sync():
    """
    Manually trigger a HubSpot performance sync.
    Fetches last 90 days of email performance and updates matched history records.
    """
    try:
        email_records = hs.fetch_email_performance(days=90)
        matched = hs.match_and_update_history(email_records)
        return {
            "synced_at": datetime.now(timezone.utc).isoformat(),
            "emails_processed": len(email_records),
            "history_records_updated": matched,
        }
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Sync failed: {str(e)}")


@router.delete("/integrations/hubspot/disconnect")
def hubspot_disconnect():
    """Remove stored HubSpot token (disconnect)."""
    import os
    token_path = Path(__file__).parent.parent.parent / "data" / "hubspot_token.json"
    if token_path.exists():
        os.remove(token_path)
    return {"disconnected": True}


# ── LinkedIn OAuth + Publish (M11) + Analytics import (M13) ──────────────────

@router.get("/auth/linkedin")
def linkedin_auth():
    """Redirect to LinkedIn OAuth authorization page."""
    try:
        url = li.get_authorization_url()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url=url)


@router.get("/auth/linkedin/callback")
def linkedin_callback(code: str = Query(...), error: str | None = Query(default=None)):
    """Handle LinkedIn OAuth callback, exchange code for token."""
    from fastapi.responses import HTMLResponse
    if error:
        return HTMLResponse(f"<p>LinkedIn auth error: {error}</p>")
    try:
        li.exchange_code(code)
    except Exception as e:
        return HTMLResponse(f"<p>Token exchange failed: {e}</p>")
    return HTMLResponse(
        "<p>LinkedIn connected! You can close this window.</p>"
        "<script>window.opener && window.opener.postMessage('linkedin_connected', '*'); setTimeout(()=>window.close(),2000);</script>"
    )


@router.get("/integrations/linkedin/status")
def linkedin_status():
    """Check LinkedIn connection status."""
    try:
        return li.get_connection_status()
    except Exception as e:
        return {"connected": False, "error": str(e)}


class LinkedInPublishRequest(BaseModel):
    content: str
    history_record_id: str | None = None


@router.post("/publish/linkedin")
def publish_to_linkedin(body: LinkedInPublishRequest):
    """
    Post content to LinkedIn. Marks the history record as published if provided.
    Returns post_urn and post_url.
    """
    if not body.content or not body.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty.")
    try:
        result = li.publish_post(body.content, body.history_record_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LinkedIn API error: {e}")
    return result


@router.post("/integrations/linkedin/sync")
def linkedin_sync():
    """Pull analytics for all published LinkedIn posts and update history outcomes."""
    try:
        updated = li.sync_linkedin_analytics()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LinkedIn sync error: {e}")
    return {"posts_updated": updated}


@router.delete("/integrations/linkedin/disconnect")
def linkedin_disconnect():
    """Remove stored LinkedIn token (disconnect)."""
    import os
    token_path = Path(__file__).parent.parent.parent / "data" / "linkedin_token.json"
    if token_path.exists():
        os.remove(token_path)
    return {"disconnected": True}


# ── Content Plan — M12 ────────────────────────────────────────────────────────

class CreatePlanItemRequest(BaseModel):
    content: str
    channel: str
    score: float | None = None
    scheduled_at: str | None = None
    history_record_id: str | None = None
    notes: str | None = None


class UpdatePlanItemRequest(BaseModel):
    status: str | None = None
    scheduled_at: str | None = None
    content: str | None = None
    notes: str | None = None


@router.post("/plan")
def add_to_plan(body: CreatePlanItemRequest):
    """Add a scored piece to the content plan."""
    if not body.content or not body.content.strip():
        raise HTTPException(status_code=400, detail="Content cannot be empty.")
    item = create_plan_item(
        content=body.content,
        channel=body.channel,
        score=body.score,
        scheduled_at=body.scheduled_at,
        history_record_id=body.history_record_id,
        notes=body.notes,
    )
    return item


@router.get("/plan")
def get_plan(status: str | None = Query(default=None)):
    """Return all plan items, optionally filtered by status."""
    return list_plan(status=status)


@router.get("/plan/{item_id}")
def get_plan_item_route(item_id: str):
    item = get_plan_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Plan item '{item_id}' not found.")
    return item


@router.patch("/plan/{item_id}")
def update_plan_item_route(item_id: str, body: UpdatePlanItemRequest):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update.")
    item = update_plan_item(item_id, updates)
    if not item:
        raise HTTPException(status_code=404, detail=f"Plan item '{item_id}' not found.")
    return item


@router.post("/plan/approve-all")
def approve_all_drafts():
    """Approve all draft items in the plan."""
    items = list_plan(status="draft")
    count = 0
    for item in items:
        update_plan_item(item["id"], {"status": "approved"})
        count += 1
    return {"approved": count}


@router.delete("/plan/{item_id}")
def delete_plan_item_route(item_id: str):
    deleted = delete_plan_item(item_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Plan item '{item_id}' not found.")
    return {"deleted": True}


@router.post("/plan/{item_id}/retry")
def retry_plan_item(item_id: str):
    """Reset a failed item back to approved so the scheduler will retry it."""
    item = get_plan_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Plan item '{item_id}' not found.")
    if item.get("status") != "failed":
        raise HTTPException(status_code=400, detail="Only failed items can be retried.")
    updated = update_plan_item(item_id, {"status": "approved", "retry_count": item.get("retry_count", 0) + 1})
    return updated


def _run_publish_scheduler():
    """Background thread: every 60s, publish all approved items whose scheduled_at is due."""
    while True:
        try:
            due = get_due_items()
            for item in due:
                try:
                    result = li.publish_post(item["content"], item.get("history_record_id"))
                    update_plan_item(item["id"], {
                        "status": "published",
                        "published_at": datetime.now(timezone.utc).isoformat(),
                        "linkedin_urn": result.get("post_urn"),
                        "linkedin_url": result.get("post_url"),
                    })
                except Exception as publish_err:
                    update_plan_item(item["id"], {
                        "status": "failed",
                        "notes": f"Publish error: {publish_err}",
                    })
        except Exception:
            pass
        _time.sleep(60)


# Start the scheduler in a daemon thread on first import
_scheduler_thread = threading.Thread(target=_run_publish_scheduler, daemon=True)
_scheduler_thread.start()
