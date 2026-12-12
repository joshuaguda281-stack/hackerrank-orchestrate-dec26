"""Statistical treatment of completed comparisons.

Pooling follows the challenge contract: an arm spans one or more deliveries,
so arm results are the sum of settled outcome counts, spend, and secondary
numerator/denominator across the arm's deliveries visible at the cutoff.
Uncertainty is reported through the underlying counts rather than an invented
significance level, and causal credit for a single creative element is given
only when the recorded design says that element is what changed.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ArmStats:
    arm_id: str
    delivery_ids: list[str]
    ad_ids: list[str]
    spend_usd: float
    outcomes: int | None
    secondary_numerator: int | None
    secondary_denominator: int | None
    cost_per_outcome: float | None
    secondary_value: float | None
    pending: bool


@dataclass
class ComparisonStats:
    comparison_id: str
    reported_on: str
    changed_element: str
    held_fixed: str
    assignment_method: str
    arms: list[ArmStats] = field(default_factory=list)
    isolates_single_element: bool = False


VARIED_KEYWORDS = {
    "language": "ad copy language",
    "opening": "video opening scene",
    "caption": "caption copy",
    "sentence": "a copy sentence",
    "cta": "call-to-action label",
    "image": "image asset",
    "still": "image composition",
    "video": "video attachment",
    "flavor": "flavor",
    "composition": "composition",
    "cup": "cup count",
    "verification": "verification instruction",
    "instruction": "instruction wording",
}


def short_varied_labels(changed_element: str) -> list[str]:
    text = (changed_element or "").lower()
    labels = [label for keyword, label in VARIED_KEYWORDS.items() if keyword in text]
    if labels:
        return labels
    clause = (changed_element or "").split(".")[0].strip()
    return [clause[:60]] if clause else ["creative element"]


HELD_FIXED_KEYWORDS = [
    ("audience", "audience"),
    ("placement", "placement"),
    ("offer", "offer"),
    ("spend", "spend per arm"),
    ("media asset", "media asset"),
    ("dates", "delivery dates"),
    ("destination", "destination"),
    ("cta label", "CTA label"),
    ("caption", "caption"),
    ("eligibility", "audience eligibility"),
]


def short_held_fixed_labels(held_fixed: str) -> list[str]:
    text = (held_fixed or "").lower()
    labels = [label for keyword, label in HELD_FIXED_KEYWORDS if keyword in text]
    return labels or ["audience", "placement", "offer", "spend per arm"]


def pool_arm(ds, request, rows_for_arm: list[dict]) -> ArmStats:
    delivery_ids = [r["delivery_id"] for r in rows_for_arm]
    spend = 0.0
    outcomes_total = 0
    outcome_seen = False
    outcome_pending = False
    num = den = 0
    secondary_seen = False
    secondary_pending = False
    ad_ids: list[str] = []
    for delivery_id in delivery_ids:
        delivery = ds.delivery_by_id[delivery_id]
        spend += float(delivery["spend_usd"] or 0)
        ad_ids.append(delivery["ad_id"])
        outcome_rows = [
            r for r in ds.outcome_by_delivery.get(delivery_id, [])
            if r["event"] == request.success_event and str(r["reported_on"]) <= request.as_of
        ]
        if outcome_rows:
            latest = max(outcome_rows, key=lambda r: str(r["reported_on"]))
            if latest.get("count") is None:
                outcome_pending = True
            else:
                outcome_seen = True
                outcomes_total += int(latest["count"])
        sec_rows = [
            r for r in ds.secondary_by_delivery.get(delivery_id, [])
            if r["metric"] == request.secondary_metric and str(r["reported_on"]) <= request.as_of
        ]
        if sec_rows:
            latest = max(sec_rows, key=lambda r: str(r["reported_on"]))
            if latest.get("numerator") is None:
                secondary_pending = True
            else:
                secondary_seen = True
                num += int(latest["numerator"])
                den += int(latest["denominator"])
    outcomes = outcomes_total if outcome_seen else None
    cpo = round(spend / outcomes, 2) if outcomes else None
    secondary_value = round(100.0 * num / den, 2) if den else None
    return ArmStats(
        arm_id=rows_for_arm[0]["arm_id"],
        delivery_ids=delivery_ids,
        ad_ids=sorted(set(ad_ids)),
        spend_usd=round(spend, 2),
        outcomes=outcomes,
        secondary_numerator=num if secondary_seen else None,
        secondary_denominator=den if secondary_seen else None,
        cost_per_outcome=cpo,
        secondary_value=secondary_value,
        pending=(outcome_pending or secondary_pending),
    )


def build_comparison_stats(ds, request, comparison: dict) -> ComparisonStats:
    rows = comparison["rows"]
    arms_by_id: dict[str, list[dict]] = {}
    for row in rows:
        arms_by_id.setdefault(row["arm_id"], []).append(row)
    stats = ComparisonStats(
        comparison_id=comparison["comparison_id"],
        reported_on=comparison["reported_on"],
        changed_element=rows[0]["changed_element"],
        held_fixed=rows[0]["held_fixed"],
        assignment_method=rows[0]["assignment_method"],
    )
    for arm_id in sorted(arms_by_id):
        stats.arms.append(pool_arm(ds, request, arms_by_id[arm_id]))
    stats.isolates_single_element = len(short_varied_labels(stats.changed_element)) == 1
    return stats


def arm_meets_limit(arm: ArmStats, operator: str, limit: float) -> bool | None:
    if arm.secondary_value is None:
        return None
    if operator == "<=":
        return arm.secondary_value <= limit + 1e-9
    return arm.secondary_value >= limit - 1e-9
