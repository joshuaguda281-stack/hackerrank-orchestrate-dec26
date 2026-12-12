"""Eligibility and cap resolution.

A placement is fundable only when all of the following hold at the cutoff:

1. the scope belongs to the request's case and is flagged eligible;
2. the ad belongs to the request's campaign (peer ads are benchmark-only);
3. the delivery evidence for the pair is visible (``delivery_date <= as_of``);
4. the secondary metric is settled and satisfies the client limit;
5. the primary metric is measurable (and positive for ``net_value``);
6. no ad-specific spend limit blocks the pair (a zero cap blocks it).

Caps are the minimum of the scope spend cap and the ad-specific limit in force;
fulfillment capacity rows without a spend cap are converted into a media cap
using the observed cost per qualifying outcome, and a zero capacity blocks the
pair outright.
"""
from __future__ import annotations

from dataclasses import dataclass

from .metrics import PairMetric


@dataclass
class ResolvedCap:
    ad_id: str
    scope_id: str
    scope_cap: float | None
    ad_cap: float | None
    blocked_reason: str | None
    capacity_units: int | None = None

    @property
    def effective_cap(self) -> float:
        caps = [c for c in (self.scope_cap, self.ad_cap) if c is not None]
        return min(caps) if caps else float("inf")


def resolve_caps(metrics: list[PairMetric]) -> dict[tuple[str, str], ResolvedCap]:
    resolved: dict[tuple[str, str], ResolvedCap] = {}
    for metric in metrics:
        blocked = None
        if metric.ad_cap is not None and metric.ad_cap <= 0:
            blocked = "ad-specific limit leaves no additional spend"
        elif metric.scope_cap is not None and metric.scope_cap <= 0:
            blocked = "scope spend cap is zero"
        capacity = None
        if metric.ad_limit_row is not None and metric.ad_limit_row.get("remaining_capacity") is not None:
            capacity = int(metric.ad_limit_row["remaining_capacity"])
        resolved[(metric.pair.ad_id, metric.pair.scope_id)] = ResolvedCap(
            ad_id=metric.pair.ad_id, scope_id=metric.pair.scope_id,
            scope_cap=metric.scope_cap, ad_cap=metric.ad_cap,
            blocked_reason=blocked, capacity_units=capacity)
    return resolved


def fundable_pairs(metrics: list[PairMetric], resolved: dict[tuple[str, str], ResolvedCap]) -> list[PairMetric]:
    selected: list[PairMetric] = []
    for metric in metrics:
        cap = resolved[(metric.pair.ad_id, metric.pair.scope_id)]
        if not metric.fundable:
            continue
        if cap.blocked_reason:
            continue
        selected.append(metric)
    return selected
