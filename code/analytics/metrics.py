"""Deterministic performance metrics for (ad, scope) evidence pairs.

Metric rules follow the worked samples exactly:

* spend is the sum of delivery spend visible at the cutoff;
* qualifying outcomes come from the latest settled outcome report per delivery
  for the request's success event (pending rows never count as zero);
* ``cost_per_outcome`` = spend / outcomes;
* ``net_value`` = outcomes * (unit value - incentive) - spend, where the unit
  value comes from the request or from signed terms quoted in the question and
  effective by the cutoff;
* ``max_confirmed_outcomes`` = settled qualifying outcomes;
* the secondary rate is 100 * summed numerator / summed denominator over
  settled rows, with pending-only pairs reported as pending and never claimed
  as passing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import schemas
from ..data.loader import Dataset
from ..retrieval.evidence_retriever import EvidencePackage, PairEvidence
from .text_signals import TextSignals, parse_signed_contribution


@dataclass
class PairMetric:
    pair: PairEvidence
    scope: dict
    ad: dict
    spend_usd: float
    qualifying_outcomes: int | None
    outcome_status: str
    pending_until: str | None
    primary_name: str
    primary_unit: str
    primary_value: float | None
    primary_status: str
    secondary_value: float | None
    secondary_status: str
    secondary_numerator: int | None
    secondary_denominator: int | None
    secondary_pending_until: str | None
    meets_limit: bool | None
    scope_cap: float | None
    ad_cap: float | None
    ad_limit_row: dict | None
    fundable: bool
    rank_key: tuple
    reservation_price_usd: float | None = None
    projected_qualifying_outcomes: int | None = None
    contribution_per_order_usd: float | None = None
    notes: list[str] = field(default_factory=list)

    def outcome_rate_label(self) -> str:
        return self.primary_value


def compute_pair_metric(ds: Dataset, package: EvidencePackage, pair: PairEvidence,
                        signals: TextSignals) -> PairMetric:
    request = package.request
    as_of = request.as_of
    scope = ds.scope_by_id[pair.scope_id]
    ad = ds.ad_by_id[pair.ad_id]

    settled_counts = [r["count"] for r in pair.outcome_reports]
    pending_outcome_dates = [str(r["settles_on"]) for r in pair.pending_outcome_reports if r.get("settles_on")]
    if settled_counts and len(pair.outcome_reports) == len(pair.deliveries):
        outcomes = int(sum(settled_counts))
        outcome_status = "confirmed"
    elif settled_counts or pair.pending_outcome_reports:
        outcomes = int(sum(settled_counts)) if settled_counts else None
        outcome_status = "pending" if not settled_counts else "partial_window"
    else:
        outcomes = None
        outcome_status = "unavailable"

    sec_num = sum(int(r["numerator"]) for r in pair.secondary_reports if r.get("numerator") is not None)
    sec_den = sum(int(r["denominator"]) for r in pair.secondary_reports if r.get("denominator") is not None)
    sec_pending_dates = [str(r["settles_on"]) for r in pair.pending_secondary_reports if r.get("settles_on")]
    if sec_den > 0:
        secondary_value = round(100.0 * sec_num / sec_den, 2)
        secondary_status = "confirmed" if not pair.pending_secondary_reports else "partial_window"
        numerator, denominator = sec_num, sec_den
    elif pair.pending_secondary_reports:
        secondary_value, secondary_status = None, "pending"
        numerator, denominator = None, sec_den or None
    else:
        secondary_value, secondary_status = None, "unavailable"
        numerator, denominator = None, None

    if secondary_value is None:
        meets = None
    else:
        eps = config_eps()
        meets = (secondary_value <= request.secondary_limit_pct + eps
                 if request.secondary_operator == "<="
                 else secondary_value >= request.secondary_limit_pct - eps)

    # primary metric
    unit_value = signals.unit_value_by_ad.get(pair.ad_id, request.outcome_value_usd)
    incentive = request.incentive_cost_usd or 0.0
    reservation_price = None
    contribution_per_order = None
    projected_outcomes = None
    reservation_terms = None
    notes: list[str] = []
    ad_limit_row = pair.ad_limit
    if request.objective == "net_value" and ad_limit_row is not None:
        contribution_per_order = parse_signed_contribution(ad_limit_row.get("reason"))
        if contribution_per_order is not None and ad_limit_row.get("max_spend_usd") is not None:
            reservation_price = float(ad_limit_row["max_spend_usd"])
    if request.objective == "cost_per_outcome":
        primary_name, primary_unit = "cost_per_outcome", "USD"
        if outcomes is not None and outcomes > 0 and outcome_status in {"confirmed", "partial_window"}:
            primary_value, primary_status = round(pair.spend_usd / outcomes, 2), outcome_status
        else:
            primary_value, primary_status = None, ("pending" if outcome_status == "pending" else "unavailable")
    elif request.objective == "net_value":
        primary_name, primary_unit = "net_value", "USD"
        if reservation_price is not None and contribution_per_order is not None:
            # Signed reservation economics: project whole qualifying outcomes from
            # the historical outcomes-per-dollar rate, then net contribution.
            if outcomes is None or pair.spend_usd <= 0:
                primary_value, primary_status = None, ("pending" if outcome_status == "pending" else "unavailable")
                reservation_terms = None
            else:
                projected_outcomes = int((reservation_price * outcomes / pair.spend_usd) // 1)
                primary_value = round(projected_outcomes * (contribution_per_order - incentive)
                                      - reservation_price, 2)
                primary_status = outcome_status
                reservation_terms = {
                    "reservation_price_usd": round(reservation_price, 2),
                    "contribution_per_order_usd": contribution_per_order,
                }
                notes.append(
                    f"signed reservation: ${reservation_price:g} booking at "
                    f"${contribution_per_order:g} contribution per qualifying order")
        elif outcomes is None or unit_value is None:
            primary_value, primary_status = None, ("pending" if outcome_status == "pending" else "unavailable")
        else:
            primary_value = round(outcomes * (unit_value - incentive) - pair.spend_usd, 2)
            primary_status = outcome_status
    else:
        primary_name, primary_unit = "max_confirmed_outcomes", "count"
        primary_value = outcomes
        primary_status = outcome_status if outcomes is not None else "unavailable"

    scope_cap = scope.get("max_spend_usd")
    # ad_limit_row already set above at line ~108; don't reassign
    ad_cap = None
    capacity_units = None
    if ad_limit_row is not None:
        if ad_limit_row.get("max_spend_usd") is not None:
            ad_cap = float(ad_limit_row["max_spend_usd"])
        elif ad_limit_row.get("remaining_capacity") is not None:
            capacity_units = int(ad_limit_row["remaining_capacity"])
            if capacity_units == 0:
                ad_cap = 0.0
            elif primary_value is not None and primary_name == "cost_per_outcome":
                ad_cap = float(int(capacity_units * primary_value))
    if ad_cap is not None and ad_cap == 0.0:
        notes.append(f"ad limit blocks additional spend: {ad_limit_row['reason']}")
    if capacity_units is not None and capacity_units > 0:
        notes.append(f"fulfillment capacity of {capacity_units} additional qualifying units")

    fundable = (
        meets is True
        and primary_value is not None
        and primary_status in {"confirmed", "partial_window"}
        and (request.objective != "net_value" or primary_value > 0)
        and (reservation_terms is None or secondary_status == "confirmed")
        and (ad_cap is None or ad_cap > 0)
    )

    if request.objective == "cost_per_outcome":
        rank_key = (primary_value if primary_value is not None else float("inf"), pair.ad_id, pair.scope_id)
    elif request.objective == "net_value" and reservation_terms is not None:
        rank_key = ((float("-inf") if primary_value is None else -primary_value),
                    pair.ad_id, pair.scope_id)
    elif request.objective == "net_value":
        per_dollar = (primary_value / pair.spend_usd) if (pair.spend_usd > 0 and primary_value is not None) else None
        rank_key = (
            (float("-inf") if per_dollar is None else -per_dollar),
            (float("-inf") if primary_value is None else -primary_value),
            pair.ad_id, pair.scope_id)
    else:
        rank_key = (-(primary_value or 0), pair.spend_usd, pair.ad_id, pair.scope_id)

    return PairMetric(
        pair=pair, scope=scope, ad=ad, spend_usd=round(pair.spend_usd, 2),
        qualifying_outcomes=outcomes, outcome_status=outcome_status,
        pending_until=min(pending_outcome_dates) if pending_outcome_dates else None,
        primary_name=primary_name, primary_unit=primary_unit,
        primary_value=primary_value, primary_status=primary_status,
        secondary_value=secondary_value, secondary_status=secondary_status,
        secondary_numerator=numerator, secondary_denominator=denominator,
        secondary_pending_until=min(sec_pending_dates) if sec_pending_dates else None,
        meets_limit=meets, scope_cap=scope_cap, ad_cap=ad_cap,
        ad_limit_row=ad_limit_row, fundable=fundable, rank_key=rank_key,
        reservation_price_usd=(round(reservation_price, 2) if reservation_price is not None else None),
        projected_qualifying_outcomes=projected_outcomes,
        contribution_per_order_usd=contribution_per_order,
        notes=notes,
    )


def config_eps() -> float:
    from .. import config
    return config.RATE_COMPARE_EPSILON


def compute_all(ds: Dataset, package: EvidencePackage, signals: TextSignals) -> list[PairMetric]:
    metrics = [compute_pair_metric(ds, package, pair, signals) for pair in package.pairs]
    metrics.sort(key=lambda m: (min(str(d["delivery_id"]) for d in m.pair.deliveries), m.pair.ad_id))
    return metrics


def to_decision_metric_rows(metrics: list[PairMetric], request) -> list[dict]:
    rows: list[dict] = []
    for metric in metrics:
        primary = schemas._metric_block(metric.primary_name, metric.primary_value,
                                       metric.primary_unit, metric.primary_status)
        secondary = schemas.secondary_block(
            request.secondary_metric, metric.secondary_value, "percent",
            metric.secondary_status, request.secondary_operator,
            request.secondary_limit_pct, metric.meets_limit,
            metric.secondary_numerator, metric.secondary_denominator)
        extra = {}
        if metric.reservation_price_usd is not None:
            extra["reservation_price_usd"] = metric.reservation_price_usd
            extra["contribution_per_order_usd"] = metric.contribution_per_order_usd
            extra["projected_qualifying_outcomes"] = metric.projected_qualifying_outcomes
        rows.append(schemas.decision_metric_row(
            metric.pair.ad_id, metric.pair.scope_id, metric.spend_usd,
            metric.qualifying_outcomes, primary, secondary, **extra))
    return rows
