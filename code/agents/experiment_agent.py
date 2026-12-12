"""Experiment agent: analyzed comparisons and proposed follow-up tests.

Completed comparisons are pooled per arm across their deliveries exactly as
the dataset defines them, and causal credit is limited to what the recorded
design isolates. Proposed tests are emitted only when the request asks for a
follow-up; their cost fields appear only when the request or a signed limit
text publishes arm prices, and ``fits_deadline`` appears only when a result
date is stated.
"""
from __future__ import annotations

from .. import schemas
from ..analytics import statistics as stats
from ..analytics.text_signals import TextSignals


def _finding_text(stat: stats.ComparisonStats, request, metric_phrase: str) -> str:
    arm_bits: list[str] = []
    for arm in stat.arms:
        piece = (f"arm {arm.arm_id} ({', '.join(arm.ad_ids)}) spent ${arm.spend_usd:g} for "
                 f"{arm.outcomes if arm.outcomes is not None else 'pending'} qualifying outcomes")
        if arm.cost_per_outcome is not None:
            piece += f" at ${arm.cost_per_outcome:g} each"
        if arm.secondary_value is not None:
            meets = stats.arm_meets_limit(arm, request.secondary_operator, request.secondary_limit_pct)
            piece += (f", with {request.secondary_metric.replace('_', ' ')} at {arm.secondary_value:g}% "
                      f"({'within' if meets else 'outside'} the {request.secondary_limit_pct:g}% limit)")
        elif arm.pending:
            piece += "; its secondary report is still pending"
        arm_bits.append(piece)
    varied = ", ".join(stats.short_varied_labels(stat.changed_element))
    caveat = ("The design varies one creative element, so the difference supports that element."
              if stat.isolates_single_element else
              "Several elements changed between the arms, so the result compares the full ad packages.")
    return (f"Completed comparison {stat.comparison_id} (reported {stat.reported_on}). " +
            "; ".join(arm_bits) + f". Varied: {varied}. {caveat}")


def build_comparisons(package, analysis, signals: TextSignals) -> list[dict]:
    request = package.request
    metric_phrase = request.secondary_metric.replace("_", " ")
    outcome_phrase = request.success_event.replace("_", " ")
    rows: list[dict] = []

    for comparison in package.comparisons:
        stat = stats.build_comparison_stats(_ds_proxy(package), request, comparison)
        rows.append(schemas.comparison_row(
            status="analyzed",
            arms=[arm.arm_id for arm in stat.arms],
            varied=stats.short_varied_labels(stat.changed_element),
            held_fixed=stats.short_held_fixed_labels(stat.held_fixed),
            comparison_id=stat.comparison_id,
            finding=_finding_text(stat, request, metric_phrase),
        ))

    if signals.asks_proposed_test:
        lead = analysis.allocation.allocations[0].ad_id if analysis.allocation.allocations else (
            analysis.shortlist[0].pair.ad_id if analysis.shortlist else None)
        if lead is None and analysis.metrics:
            ranked = sorted(analysis.metrics, key=lambda m: m.rank_key)
            lead = ranked[0].pair.ad_id
        arms = [f"A: {lead} as booked", f"B: {lead} with the recommended creative edit"]
        cost = None
        if signals.arm_price_usd is not None:
            cost = round(2 * signals.arm_price_usd + (signals.one_time_fee_usd or 0.0), 2)
        available = analysis.allocation.unallocated_budget_usd
        row = schemas.comparison_row(
            status="proposed",
            arms=arms,
            varied=["recommended creative element"],
            held_fixed=["audience", "placement", "offer", "arm spend", "delivery dates"],
            decision_rule=(f"Switch to B if {outcome_phrase} cost less per result and "
                           f"{metric_phrase} stays {'at or below' if request.secondary_operator == '<=' else 'at or above'} "
                           f"{request.secondary_limit_pct:g}% once both arms settle."),
            estimated_cost_usd=cost,
            available_for_test_usd=available if cost is not None else None,
            fits_budget=(available >= cost) if cost is not None else None,
        )
        if signals.result_date:
            settle_days = 7
            for metric in analysis.metrics:
                for report in metric.pair.secondary_reports:
                    settle_days = max(settle_days, int(report.get("window_days") or 0))
            from datetime import date, timedelta
            ready = (date.fromisoformat(request.as_of) + timedelta(days=settle_days)).isoformat()
            row["fits_deadline"] = signals.result_date >= ready
        rows.append(row)
    return rows


_DS_HOLDER: dict[str, object] = {}


def attach_dataset(ds) -> None:
    _DS_HOLDER["ds"] = ds


def _ds_proxy(package):  # pragma: no cover - kept simple for pooling
    class Proxy:
        def __getattr__(self, item):
            return getattr(_DS_HOLDER["ds"], item)
    return Proxy()
