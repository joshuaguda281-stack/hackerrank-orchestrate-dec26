"""Performance agent: computes pair metrics, caps, and the ranked shortlist."""
from __future__ import annotations

from ..analytics.allocation import AllocationResult, allocate, total_allocated
from ..analytics.eligibility import fundable_pairs, resolve_caps
from ..analytics.metrics import PairMetric, compute_all, to_decision_metric_rows
from ..analytics.text_signals import TextSignals
from ..retrieval.evidence_retriever import EvidencePackage


class PerformanceAnalysis:
    def __init__(self, metrics: list[PairMetric], resolved, shortlist,
                 allocation: AllocationResult, decision_rows: list[dict]) -> None:
        self.metrics = metrics
        self.resolved = resolved
        self.shortlist = shortlist
        self.allocation = allocation
        self.decision_rows = decision_rows

    @property
    def allocated_total(self) -> float:
        return total_allocated(self.allocation)


def analyze(package: EvidencePackage, ds, signals: TextSignals) -> PerformanceAnalysis:
    metrics = compute_all(ds, package, signals)
    resolved = resolve_caps(metrics)
    shortlist = fundable_pairs(metrics, resolved)
    allocation = allocate(package.request.budget_usd, metrics, resolved)
    decision_rows = to_decision_metric_rows(metrics, package.request)
    return PerformanceAnalysis(metrics, resolved, shortlist, allocation, decision_rows)
