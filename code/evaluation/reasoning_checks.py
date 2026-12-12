"""Reasoning audit: reads the agent traces behind the scored rows."""
from __future__ import annotations

from ..utils.tracing import load_trace


def trace_checks(case_id: str, row: dict) -> list[str]:
    problems: list[str] = []
    trace = load_trace(case_id)
    if trace is None:
        return [f"{case_id}: missing agent trace"]
    if trace.get("cutoff_enforced") is not True:
        problems.append(f"{case_id}: trace does not attest cutoff enforcement")
    if not trace.get("retrieval_log"):
        problems.append(f"{case_id}: trace has no retrieval log")
    funded = [(a["ad_id"], a["scope_id"]) for a in trace.get("allocations", [])]
    row_funded = [(a["ad_variant_id"], a["scope"]["scope_id"]) for a in row["allocations"]]
    if funded != row_funded:
        problems.append(f"{case_id}: trace allocations do not match the output row")
    ranked = trace.get("ranked_fundable") or []
    for ad_id, scope_id in row_funded:
        if f"{ad_id}/{scope_id}" not in ranked:
            problems.append(f"{case_id}: funded {ad_id}/{scope_id} absent from the ranked shortlist")
    metrics_by_pair = {(m["ad_id"], m["scope_id"]): m for m in trace.get("pair_metrics", [])}
    for ad_id, scope_id in row_funded:
        metric = metrics_by_pair.get((ad_id, scope_id))
        if metric is None:
            problems.append(f"{case_id}: funded {ad_id}/{scope_id} missing pair metrics in trace")
        elif metric.get("fundable") is not True:
            problems.append(f"{case_id}: funded {ad_id}/{scope_id} flagged not fundable in trace")
    return problems


def objective_alignment_checks(case_id: str, row: dict, request) -> list[str]:
    problems: list[str] = []
    expected_primary = ("net_value" if request.objective == "net_value"
                        else "max_confirmed_outcomes" if request.objective == "max_confirmed_outcomes"
                        else "cost_per_outcome")
    for metric in row["decision_metrics"]:
        if metric["primary"]["name"] != expected_primary:
            problems.append(f"{case_id}: primary metric {metric['primary']['name']} != {expected_primary}")
        if metric["secondary"]["name"] != request.secondary_metric:
            problems.append(f"{case_id}: secondary metric mismatch")
        if metric["secondary"]["operator"] != request.secondary_operator:
            problems.append(f"{case_id}: secondary operator mismatch")
        if metric["secondary"]["limit"] is None or abs(
                float(metric["secondary"]["limit"]) - request.secondary_limit_pct) > 1e-9:
            problems.append(f"{case_id}: secondary limit mismatch")
    if not row["allocations"] and float(row["unallocated_budget_usd"]) <= 0 and request.budget_usd > 0:
        problems.append(f"{case_id}: budget fully consumed without any allocation")
    return problems
