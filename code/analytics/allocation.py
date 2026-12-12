"""Transparent budget allocation.

Policy (mirrors the worked samples): rank fundable (ad, scope) placements by
the request objective -- cheapest cost per outcome first, highest net value per
dollar of spend first, or most confirmed outcomes first -- then allocate
greedily, each placement taking the smallest of the scope's remaining cap,
the ad-specific cap in force, and the budget still uncommitted. Money the
evidence does not support stays unallocated; caps are never exceeded and the
rollout always reconciles to the request budget.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .eligibility import ResolvedCap
from .metrics import PairMetric


@dataclass
class Allocation:
    ad_id: str
    scope_id: str
    allocation_usd: float
    cap_used: str


@dataclass
class AllocationResult:
    allocations: list[Allocation] = field(default_factory=list)
    unallocated_budget_usd: float = 0.0
    ranked_pairs: list[tuple[PairMetric, ResolvedCap]] = field(default_factory=list)
    skipped: list[tuple[str, str, str]] = field(default_factory=list)


def allocate(budget: float, metrics: list[PairMetric],
             resolved: dict[tuple[str, str], ResolvedCap]) -> AllocationResult:
    candidates = [m for m in metrics if m.fundable]
    candidates.sort(key=lambda m: m.rank_key)
    ranked: list[tuple[PairMetric, ResolvedCap]] = []
    for metric in candidates:
        ranked.append((metric, resolved[(metric.pair.ad_id, metric.pair.scope_id)]))

    remaining = float(budget)
    scope_remaining: dict[str, float] = {}
    allocations: list[Allocation] = []
    skipped: list[tuple[str, str, str]] = []

    for metric, cap in ranked:
        scope_id = metric.pair.scope_id
        if scope_id not in scope_remaining:
            scope_remaining[scope_id] = float(cap.scope_cap) if cap.scope_cap is not None else float("inf")
        room = min(scope_remaining[scope_id], cap.ad_cap if cap.ad_cap is not None else float("inf"))
        if room <= 0:
            skipped.append((metric.pair.ad_id, scope_id, "no cap room"))
            continue
        amount = min(room, remaining)
        if amount <= 0:
            skipped.append((metric.pair.ad_id, scope_id, "budget exhausted"))
            continue
        allocations.append(Allocation(metric.pair.ad_id, scope_id, round(amount, 2),
                                       "scope/ad caps and remaining budget"))
        remaining -= amount
        scope_remaining[scope_id] -= amount
        if remaining <= 1e-9:
            break

    unallocated = round(max(remaining, 0.0), 2)
    return AllocationResult(allocations=allocations, unallocated_budget_usd=unallocated,
                            ranked_pairs=ranked, skipped=skipped)


def total_allocated(result: AllocationResult) -> float:
    return round(sum(a.allocation_usd for a in result.allocations), 2)
