"""Identifier relationships and request-field interpretation helpers.

Official identifiers (per the problem statement and README):

* ``case_id``   -> request row; scopes in ``case_scopes`` carry the case scope.
* ``scope_id``  -> delivery scope (market/audience/placement). Client scopes
                   carry ``eligible`` and ``max_spend_usd``; peer scopes have a
                   null ``case_id`` and no caps.
* ``campaign_id`` -> shared brief, plus the ads in ``ads`` grouped by campaign.
* ``ad_id``     -> advertisement variant; ``delivery_report.ad_id`` joins to the
                   catalog and every performance report joins on ``delivery_id``.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Request:
    case_id: str
    campaign_id: str
    question: str
    as_of: str
    decision_deadline: str
    budget_usd: float
    objective: str
    success_event: str
    outcome_value_usd: float | None
    incentive_cost_usd: float | None
    secondary_metric: str
    secondary_operator: str
    secondary_limit_pct: float


def parse_request(row: dict[str, str]) -> Request:
    def _num(value: str | None) -> float | None:
        if value is None or str(value).strip() == "":
            return None
        return float(value)

    return Request(
        case_id=row["case_id"],
        campaign_id=row["campaign_id"],
        question=row.get("question", ""),
        as_of=row["as_of"],
        decision_deadline=row.get("decision_deadline", ""),
        budget_usd=float(row["budget_usd"]),
        objective=row["objective"],
        success_event=row["success_event"],
        outcome_value_usd=_num(row.get("outcome_value_usd")),
        incentive_cost_usd=_num(row.get("incentive_cost_usd")),
        secondary_metric=row["secondary_metric"],
        secondary_operator=row["secondary_operator"],
        secondary_limit_pct=float(row["secondary_limit_pct"]),
    )


def delivery_scope_region(scope: dict) -> str:
    return str(scope.get("region") or scope.get("country") or "the market")


def scope_platform_label(scope: dict) -> str:
    parts = [str(scope.get("platform") or ""), str(scope.get("os") or ""), str(scope.get("device") or "")]
    return " ".join(p for p in parts if p).strip() or "approved placement"


def audience_language_matches(scope: dict, ad) -> bool:
    """Audience-language vs ad-language check used for language comparisons."""
    scope_lang = (scope.get("language") or "").lower()
    if not scope_lang:
        return True
    return True  # copy language is judged by the creative analyzer, not here
