"""
Self-calibrating feedback loop engine.

Ingests real-world campaign results, computes calibration gaps between
predicted PoA and actual conversion rates, and adjusts per-ICP dimension
weights to improve future prediction accuracy.

Algorithm:
  - gap = predicted_poa - actual_conversion_rate (normalized 0-100)
  - For each dimension, adjust weight proportional to its contribution
    to the prediction error using a conservative learning rate
  - Weights are clipped to a minimum floor and renormalized to sum to 1.0
  - Calibration kicks in after ≥2 campaigns for an ICP (prevents one-shot overfit)
"""

import uuid
from datetime import datetime, timezone
from typing import Optional

from ..models.calibration import (
    AccuracyDataPoint,
    CalibrationDashboard,
    CalibrationGap,
    CampaignRecord,
    CampaignResult,
    CreateCampaignRequest,
    ICPCalibrationState,
    IngestResultRequest,
)
from ..storage.store import load_list, save_list

# Default weights mirror the scorer's DIMENSION_WEIGHTS
DEFAULT_WEIGHTS: dict[str, float] = {
    "psychographic": 0.35,
    "environmental": 0.25,
    "historical": 0.20,
    "semantic": 0.20,
}

# Calibration hyper-parameters
LEARNING_RATE = 0.05   # conservative - prevents wild swings
MIN_WEIGHT = 0.05      # floor - no dimension can vanish entirely
GAP_THRESHOLD = 5.0    # gaps within ±5 points are considered "Accurate"
MIN_CAMPAIGNS_TO_ADJUST = 2  # need at least 2 data points before adjusting


class CalibrationEngine:
    """
    Manages the full calibration lifecycle:

    1. create_campaign()   - store a prediction before a campaign launches
    2. ingest_result()     - record real-world results after the campaign runs
    3. get_weights()       - return calibrated weights for an ICP (or defaults)
    4. get_dashboard()     - aggregate accuracy stats for the dashboard
    """

    # ── Campaign records ─────────────────────────────────────────────────────

    def create_campaign(self, req: CreateCampaignRequest) -> CampaignRecord:
        """Store a prediction record so it can be calibrated later."""
        campaign_id = req.campaign_id or str(uuid.uuid4())

        record = CampaignRecord(
            campaign_id=campaign_id,
            icp_id=req.icp_id,
            icp_name=req.icp_name,
            predicted_poa=req.predicted_poa,
            dimension_scores=req.dimension_scores,
            channel=req.channel,
            created_at=_now(),
        )

        campaigns = load_list("campaigns.json")
        # Upsert by campaign_id
        campaigns = [c for c in campaigns if c["campaign_id"] != campaign_id]
        campaigns.append(record.model_dump())
        save_list("campaigns.json", campaigns)

        return record

    def get_campaign(self, campaign_id: str) -> Optional[CampaignRecord]:
        campaigns = load_list("campaigns.json")
        data = next((c for c in campaigns if c["campaign_id"] == campaign_id), None)
        return CampaignRecord(**data) if data else None

    # ── Result ingestion + gap analysis ──────────────────────────────────────

    def ingest_result(self, campaign_id: str, req: IngestResultRequest) -> CalibrationGap:
        """
        Ingest real-world campaign results, compute the calibration gap,
        update the ICP's calibration state, and return the gap analysis.
        """
        record = self.get_campaign(campaign_id)
        if record is None:
            raise ValueError(f"Campaign '{campaign_id}' not found. Create it first with POST /campaigns.")

        # Compute actual conversion rate normalised to 0-100 scale
        actual_rate = (req.conversions / req.impressions) * 100.0

        # Persist result
        result = CampaignResult(
            campaign_id=campaign_id,
            impressions=req.impressions,
            clicks=req.clicks,
            conversions=req.conversions,
            replies=req.replies,
            notes=req.notes,
            ingested_at=_now(),
        )
        results = load_list("results.json")
        results = [r for r in results if r["campaign_id"] != campaign_id]
        results.append(result.model_dump())
        save_list("results.json", results)

        gap = record.predicted_poa - actual_rate

        # Gap label
        if abs(gap) <= GAP_THRESHOLD:
            gap_label = "Accurate"
        elif gap > 0:
            gap_label = "Over-predicted"
        else:
            gap_label = "Under-predicted"

        # Update calibration state (adjusts weights if enough data)
        self._update_calibration_state(record, actual_rate, gap)

        # Dimension contributions using *current* (possibly just-updated) weights
        weights = self.get_weights(record.icp_id)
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
            gap_label=gap_label,
            dimension_contributions=dim_contributions,
        )

    # ── Weights ───────────────────────────────────────────────────────────────

    def get_weights(self, icp_id: str) -> dict[str, float]:
        """Return calibrated weights for an ICP, or defaults if uncalibrated."""
        state = self._load_state(icp_id)
        return state.dimension_weights if state else dict(DEFAULT_WEIGHTS)

    # ── Calibration state ─────────────────────────────────────────────────────

    def get_calibration_state(self, icp_id: str) -> Optional[ICPCalibrationState]:
        return self._load_state(icp_id)

    # ── Dashboard ─────────────────────────────────────────────────────────────

    def get_dashboard(self) -> CalibrationDashboard:
        campaigns = load_list("campaigns.json")
        results = load_list("results.json")
        states = load_list("calibration.json")

        result_map = {r["campaign_id"]: r for r in results}

        summaries = []
        total_gap = 0.0
        calibrated_count = 0

        for c in campaigns:
            r = result_map.get(c["campaign_id"])
            if r:
                actual_rate = (r["conversions"] / r["impressions"]) * 100.0 if r["impressions"] > 0 else 0.0
                gap = c["predicted_poa"] - actual_rate
                summaries.append({
                    "campaign_id": c["campaign_id"],
                    "icp_name": c["icp_name"],
                    "channel": c["channel"],
                    "predicted_poa": round(c["predicted_poa"], 2),
                    "actual_rate": round(actual_rate, 2),
                    "gap": round(gap, 2),
                    "gap_label": (
                        "Accurate" if abs(gap) <= GAP_THRESHOLD
                        else ("Over-predicted" if gap > 0 else "Under-predicted")
                    ),
                    "created_at": c["created_at"],
                })
                total_gap += abs(gap)
                calibrated_count += 1

        mae = round(total_gap / calibrated_count, 2) if calibrated_count > 0 else None

        # Sort newest first
        summaries.sort(key=lambda x: x["created_at"], reverse=True)

        return CalibrationDashboard(
            total_campaigns=len(campaigns),
            calibrated_campaigns=calibrated_count,
            mean_absolute_error=mae,
            campaign_summaries=summaries,
            icp_calibration_states=[s for s in states],
        )

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _load_state(self, icp_id: str) -> Optional[ICPCalibrationState]:
        states = load_list("calibration.json")
        data = next((s for s in states if s["icp_id"] == icp_id), None)
        if data is None:
            return None
        # Deserialize nested AccuracyDataPoint list
        data = dict(data)
        data["accuracy_history"] = [AccuracyDataPoint(**p) for p in data.get("accuracy_history", [])]
        return ICPCalibrationState(**data)

    def _save_state(self, state: ICPCalibrationState) -> None:
        states = load_list("calibration.json")
        states = [s for s in states if s["icp_id"] != state.icp_id]
        # Serialize AccuracyDataPoint list back to dicts
        data = state.model_dump()
        states.append(data)
        save_list("calibration.json", states)

    def _update_calibration_state(
        self,
        record: CampaignRecord,
        actual_rate: float,
        gap: float,
    ) -> None:
        state = self._load_state(record.icp_id)

        if state is None:
            state = ICPCalibrationState(
                icp_id=record.icp_id,
                icp_name=record.icp_name,
                dimension_weights=dict(DEFAULT_WEIGHTS),
                calibration_count=0,
                accuracy_history=[],
                mean_absolute_error=0.0,
                last_updated=_now(),
            )

        # Add data point
        state.accuracy_history.append(
            AccuracyDataPoint(
                campaign_id=record.campaign_id,
                predicted_poa=round(record.predicted_poa, 2),
                actual_rate=round(actual_rate, 2),
                gap=round(gap, 2),
                timestamp=_now(),
            )
        )
        state.calibration_count += 1

        # Update MAE
        all_gaps = [abs(p.gap) for p in state.accuracy_history]
        state.mean_absolute_error = round(sum(all_gaps) / len(all_gaps), 2)

        # Adjust weights once we have enough data and the gap is significant
        if state.calibration_count >= MIN_CAMPAIGNS_TO_ADJUST and abs(gap) > GAP_THRESHOLD:
            state.dimension_weights = _adjust_weights(
                state.dimension_weights,
                record.dimension_scores,
                gap,
            )

        state.last_updated = _now()
        self._save_state(state)


# ── Weight adjustment ─────────────────────────────────────────────────────────

def _adjust_weights(
    current_weights: dict[str, float],
    dim_scores: dict[str, float],
    gap: float,
) -> dict[str, float]:
    """
    Gradient-like weight adjustment based on calibration gap.

    Logic:
      - If gap > 0 (over-predicted): dimensions that scored high contributed
        to over-confidence - nudge their weights down.
      - If gap < 0 (under-predicted): dimensions that scored high were
        under-weighted - nudge their weights up.
      - The adjustment magnitude is proportional to the normalised gap
        and the dimension's normalised score.
      - Weights are floored at MIN_WEIGHT and renormalised to sum to 1.0.
    """
    new_weights = dict(current_weights)
    normalised_gap = gap / 100.0  # -1.0 to 1.0

    for dim in new_weights:
        score = dim_scores.get(dim, 50.0)
        normalised_score = score / 100.0  # 0.0 to 1.0

        # Direction: over-prediction reduces the weight of high-scoring dims
        adjustment = -LEARNING_RATE * normalised_gap * normalised_score
        new_weights[dim] = max(MIN_WEIGHT, new_weights[dim] + adjustment)

    # Renormalise
    total = sum(new_weights.values())
    return {dim: round(w / total, 4) for dim, w in new_weights.items()}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
