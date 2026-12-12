"""Typed structures and JSON-schema style validation for agent outputs.

The output contract (``dataset/output_json.md``) is enforced here before any
row is written, so malformed model output can never reach ``output.csv``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

PRIMARY_STATUSES = {"confirmed", "pending", "unavailable", "partial_window", "projected"}
SECONDARY_STATUSES = PRIMARY_STATUSES
OPERATORS = {"<=", ">="}


def _clean_number(value: Any) -> Any:
    """Return ints for integral floats so JSON stays compact and stable."""
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return value
    if f != f:  # NaN
        return None
    if abs(f - round(f)) < 1e-9:
        return int(round(f))
    return round(f, 2)


def _metric_block(name: str, value: Any, unit: str, status: str) -> dict:
    if status not in PRIMARY_STATUSES:
        raise ValueError(f"invalid metric status {status!r}")
    return {"name": name, "value": _clean_number(value), "unit": unit, "status": status}


def secondary_block(metric: str, value: Any, unit: str, status: str,
                   operator: str, limit: Any, meets_limit: Any,
                   numerator: Any = None, denominator: Any = None) -> dict:
    """Build the secondary metric block, including the mandatory limit check."""
    block = _metric_block(metric, value, unit, status)
    if operator not in OPERATORS:
        raise ValueError(f"invalid secondary operator {operator!r}")
    block.update({
        "operator": operator,
        "limit": _clean_number(limit),
        "meets_limit": meets_limit,
    })
    if numerator is not None and denominator is not None:
        block["numerator"] = _clean_number(numerator)
        block["denominator"] = _clean_number(denominator)
    return block


def allocation_row(ad_variant_id: str, scope_id: str, allocation_usd: Any) -> dict:
    if allocation_usd is None or float(allocation_usd) < 0:
        raise ValueError("allocation must be a non-negative amount")
    return {
        "ad_variant_id": ad_variant_id,
        "scope": {"scope_id": scope_id},
        "allocation_usd": _clean_number(allocation_usd),
    }


def decision_metric_row(ad_variant_id: str, scope_id: str, spend_usd: Any,
                        qualifying_outcomes: Any, primary: dict, secondary: dict,
                        **extra: Any) -> dict:
    row = {
        "ad_variant_id": ad_variant_id,
        "scope": {"scope_id": scope_id},
        "spend_usd": _clean_number(spend_usd),
        "qualifying_outcomes": _clean_number(qualifying_outcomes),
        "primary": primary,
        "secondary": secondary,
    }
    row.update({key: value for key, value in extra.items() if value is not None})
    validate_decision_metric_row(row)
    return row


def validate_decision_metric_row(row: dict) -> None:
    for key in ("ad_variant_id", "scope", "primary", "secondary"):
        if key not in row:
            raise ValueError(f"decision metric row missing {key}")
    if set(row["scope"].keys()) != {"scope_id"}:
        raise ValueError("scope object must carry exactly scope_id")
    for block_name in ("primary", "secondary"):
        block = row[block_name]
        for key in ("name", "value", "unit", "status"):
            if key not in block:
                raise ValueError(f"{block_name} block missing {key}")
        if block["status"] not in PRIMARY_STATUSES:
            raise ValueError(f"{block_name} status not in vocabulary")
        if block["value"] is None and block["status"] in {"confirmed", "partial_window"}:
            raise ValueError(f"{block_name} confirmed/partial rows need a value")
    sec = row["secondary"]
    for key in ("operator", "limit", "meets_limit"):
        if key not in sec:
            raise ValueError(f"secondary block missing {key}")
    if sec["operator"] not in OPERATORS:
        raise ValueError("secondary operator must be <= or >=")
    if sec["meets_limit"] not in (True, False, None):
        raise ValueError("meets_limit must be true, false or null")


def creative_recommendation_row(ad_variant_id: str | None, element: str,
                                proposed_change: str, reference: str | None = None,
                                reason: str | None = None, source_id: str | None = None) -> dict:
    row = {
        "ad_variant_id": ad_variant_id,
        "element": element,
        "proposed_change": proposed_change,
    }
    if reference:
        row["reference"] = reference
    if reason:
        row["reason"] = reason
    if source_id:
        row["source_id"] = source_id
    return row


def comparison_row(*, status: str, arms: list[str], varied: list[str], held_fixed: list[str],
                   comparison_id: str | None = None, finding: str | None = None,
                   decision_rule: str | None = None, estimated_cost_usd: Any = None,
                   available_for_test_usd: Any = None, fits_budget: bool | None = None,
                   fits_deadline: bool | None = None) -> dict:
    if status not in {"analyzed", "proposed"}:
        raise ValueError("comparison status must be analyzed or proposed")
    row: dict[str, Any] = {"status": status}
    row["comparison_id"] = comparison_id
    row["arms"] = list(arms)
    row["varied"] = list(varied)
    row["held_fixed"] = list(held_fixed)
    if finding:
        row["finding"] = finding
    if decision_rule:
        row["decision_rule"] = decision_rule
    if estimated_cost_usd is not None:
        row["estimated_cost_usd"] = _clean_number(estimated_cost_usd)
    if available_for_test_usd is not None:
        row["available_for_test_usd"] = _clean_number(available_for_test_usd)
    if fits_budget is not None:
        row["fits_budget"] = bool(fits_budget)
    if fits_deadline is not None:
        row["fits_deadline"] = bool(fits_deadline)
    return row


def evidence_ref_row(source_id: str, detail: str) -> dict:
    if not source_id or not isinstance(source_id, str):
        raise ValueError("evidence ref needs a non-empty source_id")
    return {"source_id": source_id, "detail": detail}


@dataclass
class CaseResult:
    """One scored decision, fully validated before serialization."""

    case_id: str
    allocations: list[dict] = field(default_factory=list)
    unallocated_budget_usd: Any = None
    decision_metrics: list[dict] = field(default_factory=list)
    creative_recommendations: list[dict] = field(default_factory=list)
    comparisons: list[dict] = field(default_factory=list)
    evidence_refs: list[dict] = field(default_factory=list)
    rationale: str = ""
    trace: dict[str, Any] = field(default_factory=dict)

    def to_csv_row(self) -> dict:
        import json

        def dumps(payload: list[dict]) -> str:
            return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))

        for alloc in self.allocations:
            allocation_row(alloc["ad_variant_id"], alloc["scope"]["scope_id"], alloc["allocation_usd"])
        for row in self.decision_metrics:
            validate_decision_metric_row(row)
        return {
            "case_id": self.case_id,
            "allocations_json": dumps(self.allocations),
            "unallocated_budget_usd": _clean_number(self.unallocated_budget_usd),
            "decision_metrics_json": dumps(self.decision_metrics),
            "creative_recommendations_json": dumps(self.creative_recommendations),
            "comparisons_json": dumps(self.comparisons),
            "evidence_refs_json": dumps(self.evidence_refs),
            "rationale": self.rationale,
        }
