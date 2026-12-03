"""
M17 — Auto-calibrating dimension weights per channel.

Uses Spearman rank correlation between each dimension score and actual
performance to determine which dimensions actually predict outcomes on
each channel. Applies 30% damping to prevent wild swings on small samples.

Minimum: 5 outcome records per channel before calibration runs.
"""

import statistics
from datetime import datetime, timezone

from ..storage.history import list_history
from ..storage.channel_weights import load_channel, save_channel, load_all

_MIN_RECORDS = 5
_DAMPING = 0.30  # 30% — blend new weights toward observed, 70% toward current

DIMENSION_KEYS = ["psychographic", "environmental", "historical", "semantic"]

# Channel-specific priors (mirrors scorer.CHANNEL_WEIGHTS)
CHANNEL_PRIORS: dict[str, dict[str, float]] = {
    "linkedin":        {"psychographic": 0.35, "environmental": 0.20, "historical": 0.15, "semantic": 0.30},
    "cold_email":      {"psychographic": 0.35, "environmental": 0.20, "historical": 0.30, "semantic": 0.15},
    "ad_copy":         {"psychographic": 0.40, "environmental": 0.15, "historical": 0.10, "semantic": 0.35},
    "outbound_dm":     {"psychographic": 0.30, "environmental": 0.30, "historical": 0.20, "semantic": 0.20},
    "blog_post":       {"psychographic": 0.30, "environmental": 0.20, "historical": 0.25, "semantic": 0.25},
}
DEFAULT_PRIOR: dict[str, float] = {"psychographic": 0.35, "environmental": 0.25, "historical": 0.20, "semantic": 0.20}


def _spearman_correlation(x: list[float], y: list[float]) -> float:
    """Spearman rank correlation without scipy."""
    n = len(x)
    if n < 3:
        return 0.0

    def ranks(vals: list[float]) -> list[float]:
        sorted_vals = sorted(enumerate(vals), key=lambda t: t[1])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i
            while j < n - 1 and sorted_vals[j + 1][1] == sorted_vals[j][1]:
                j += 1
            avg_rank = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[sorted_vals[k][0]] = avg_rank
            i = j + 1
        return r

    rx = ranks(x)
    ry = ranks(y)
    mean_rx = statistics.mean(rx)
    mean_ry = statistics.mean(ry)
    num = sum((rx[i] - mean_rx) * (ry[i] - mean_ry) for i in range(n))
    den_x = sum((v - mean_rx) ** 2 for v in rx) ** 0.5
    den_y = sum((v - mean_ry) ** 2 for v in ry) ** 0.5
    if den_x == 0 or den_y == 0:
        return 0.0
    return num / (den_x * den_y)


def _normalize_performance(records: list[dict]) -> list[float | None]:
    """
    Convert raw outcome metrics to a 0-100 normalized scale per channel.
    Uses median as midpoint; values above median map to >50, below to <50.
    """
    perf_vals = []
    for r in records:
        outcome = r.get("outcome") or {}
        for key in ("impressions", "clicks", "opens", "replies", "leads", "conversions", "views", "score"):
            v = outcome.get(key)
            if isinstance(v, (int, float)):
                perf_vals.append(v)
                break
        else:
            perf_vals.append(None)

    valid = [v for v in perf_vals if v is not None]
    if not valid:
        return [None] * len(records)

    med = statistics.median(valid)
    if med == 0:
        med = 1.0

    normalized = []
    for v in perf_vals:
        if v is None:
            normalized.append(None)
        else:
            normalized.append(min(100.0, max(0.0, 50.0 * (v / med))))

    return normalized


def analyze_channel_calibration(channel: str, min_records: int = _MIN_RECORDS) -> dict | None:
    """
    Compute calibrated dimension weights for a channel.

    Returns a dict with new weights and metadata, or None if below threshold.
    """
    all_records, _ = list_history(channel=channel, has_outcomes=True, limit=1000)

    if len(all_records) < min_records:
        return None

    perf_normalized = _normalize_performance(all_records)

    paired: list[tuple[dict[str, float], float]] = []
    for rec, perf in zip(all_records, perf_normalized):
        if perf is None:
            continue
        dim_scores = rec.get("dimension_scores") or {}
        if not all(k in dim_scores for k in DIMENSION_KEYS):
            continue
        paired.append((dim_scores, perf))

    if len(paired) < min_records:
        return None

    dim_score_lists = {dim: [p[0][dim] for p in paired] for dim in DIMENSION_KEYS}
    perf_list = [p[1] for p in paired]

    correlations = {}
    for dim in DIMENSION_KEYS:
        corr = _spearman_correlation(dim_score_lists[dim], perf_list)
        correlations[dim] = max(0.01, corr)  # floor at 0.01 so no dim vanishes entirely

    total_corr = sum(correlations.values())
    observed_weights = {dim: round(correlations[dim] / total_corr, 4) for dim in DIMENSION_KEYS}

    prior = CHANNEL_PRIORS.get(channel, DEFAULT_PRIOR)

    # 30% damping: blend toward observed, preserve 70% of current/prior
    entry = load_channel(channel)
    current = entry["weights"] if entry else prior

    new_weights = {}
    for dim in DIMENSION_KEYS:
        blended = (1 - _DAMPING) * current.get(dim, prior[dim]) + _DAMPING * observed_weights[dim]
        new_weights[dim] = round(blended, 4)

    total = sum(new_weights.values())
    new_weights = {dim: round(v / total, 4) for dim, v in new_weights.items()}

    return {
        "weights": new_weights,
        "observed_weights": observed_weights,
        "correlations": {dim: round(v, 4) for dim, v in correlations.items()},
        "records_used": len(paired),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def run_calibration_update() -> dict:
    """
    Run calibration analysis for all channels that have ≥5 outcome records.
    Returns a summary of what was updated.
    """
    all_records, _ = list_history(has_outcomes=True, limit=10000)

    channels: set[str] = set()
    for r in all_records:
        ch = (r.get("channel") or "").lower()
        if ch:
            channels.add(ch)

    updated = []
    skipped = []

    for ch in sorted(channels):
        result = analyze_channel_calibration(ch)
        if result is None:
            ch_records, _ = list_history(channel=ch, has_outcomes=True, limit=10)
            skipped.append({"channel": ch, "records": len(ch_records), "reason": f"below {_MIN_RECORDS}-record threshold"})
            continue

        entry = load_channel(ch)
        prev_weights = entry["weights"] if entry else CHANNEL_PRIORS.get(ch, DEFAULT_PRIOR)

        history_entry = {
            "updated_at": result["updated_at"],
            "records_used": result["records_used"],
            "weights": result["weights"],
            "prev_weights": prev_weights,
        }

        history = (entry or {}).get("history", [])
        history.append(history_entry)

        save_channel(ch, {
            "weights": result["weights"],
            "observed_weights": result["observed_weights"],
            "correlations": result["correlations"],
            "records_used": result["records_used"],
            "updated_at": result["updated_at"],
            "history": history[-20:],  # keep last 20 runs
        })

        updated.append({
            "channel": ch,
            "prev_weights": prev_weights,
            "new_weights": result["weights"],
            "records_used": result["records_used"],
            "correlations": result["correlations"],
        })

    return {
        "updated": updated,
        "skipped": skipped,
        "run_at": datetime.now(timezone.utc).isoformat(),
    }
