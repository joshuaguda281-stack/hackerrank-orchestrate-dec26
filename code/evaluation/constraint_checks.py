"""Budget, eligibility, and secondary-limit constraint checks."""
from __future__ import annotations

from .. import config
from ..data.loader import Dataset
from ..data.relationships import parse_request


def budget_checks(row: dict, ds: Dataset) -> list[str]:
    problems: list[str] = []
    request = parse_request(ds.request_by_case[row["case_id"]])
    allocations = row["allocations"]
    total = round(sum(float(a["allocation_usd"]) for a in allocations), 2)
    unallocated = float(row["unallocated_budget_usd"])
    if any(float(a["allocation_usd"]) < 0 for a in allocations):
        problems.append("negative allocation")
    if unallocated < 0:
        problems.append("negative unallocated budget")
    if total > request.budget_usd + config.BUDGET_TOLERANCE_USD:
        problems.append(f"allocations ${total} exceed budget ${request.budget_usd}")
    if abs(total + unallocated - request.budget_usd) > config.BUDGET_TOLERANCE_USD:
        problems.append("allocations plus unallocated do not reconcile to the request budget")
    return problems


def eligibility_checks(row: dict, ds: Dataset) -> list[str]:
    problems: list[str] = []
    request = parse_request(ds.request_by_case[row["case_id"]])
    eligible_scopes = {s["scope_id"] for s in ds.scopes_by_case.get(request.case_id, [])
                       if s["eligible"] == 1}
    client_ads = {a["ad_id"] for a in ds.client_ads(request.campaign_id)}
    scope_spend: dict[str, float] = {}
    for allocation in row["allocations"]:
        ad_id = allocation["ad_variant_id"]
        scope_id = allocation["scope"]["scope_id"]
        if scope_id not in eligible_scopes:
            problems.append(f"allocation to ineligible/unknown scope {scope_id}")
        if ad_id not in client_ads:
            problems.append(f"allocation to non-client ad {ad_id}")
        scope_spend[scope_id] = scope_spend.get(scope_id, 0.0) + float(allocation["allocation_usd"])
    for scope_id, spend in scope_spend.items():
        scope = ds.scope_by_id.get(scope_id)
        if scope is None:
            continue
        cap = scope.get("max_spend_usd")
        if cap is not None and spend > float(cap) + config.BUDGET_TOLERANCE_USD:
            problems.append(f"scope {scope_id} funded ${spend} over its ${cap} cap")
    for allocation in row["allocations"]:
        ad_id = allocation["ad_variant_id"]
        scope_id = allocation["scope"]["scope_id"]
        limits = [
            l for l in ds.ad_limits_by_scope_ad.get((scope_id, ad_id), [])
            if str(l["effective_on"]) <= request.as_of and str(l["reported_on"]) <= request.as_of
        ]
        if limits:
            limit = max(limits, key=lambda l: (str(l["effective_on"]), str(l["reported_on"])))
            if limit.get("max_spend_usd") is not None and float(allocation["allocation_usd"]) > float(limit["max_spend_usd"]) + config.BUDGET_TOLERANCE_USD:
                problems.append(f"ad limit {limit['limit_id']} exceeded for {ad_id}/{scope_id}")
    funded_pair_ids = {(a["ad_variant_id"], a["scope"]["scope_id"]) for a in row["allocations"]}
    for ad_id, scope_id in funded_pair_ids:
        pair_metric = next((m for m in row["decision_metrics"]
                            if m["ad_variant_id"] == ad_id and m["scope"]["scope_id"] == scope_id), None)
        if pair_metric is None:
            problems.append(f"funded pair {ad_id}/{scope_id} missing from decision metrics")
            continue
        if pair_metric["primary"].get("name") == "net_value" and pair_metric["primary"].get("value") is not None:
            if float(pair_metric["primary"]["value"]) <= 0:
                problems.append(f"funded pair {ad_id}/{scope_id} booked a non-positive net value")
        secondary = pair_metric["secondary"]
        if secondary.get("meets_limit") is not True:
            problems.append(f"funded pair {ad_id}/{scope_id} lacks a confirmed secondary limit pass")
        if secondary.get("status") == "pending":
            problems.append(f"funded pair {ad_id}/{scope_id} relies on pending secondary evidence")
        if pair_metric["primary"].get("value") is None:
            problems.append(f"funded pair {ad_id}/{scope_id} lacks a settled primary value")
    return problems


def secondary_status_checks(row: dict) -> list[str]:
    problems: list[str] = []
    for metric in row["decision_metrics"]:
        secondary = metric["secondary"]
        value, status = secondary.get("value"), secondary.get("status")
        if status in {"confirmed", "partial_window"} and value is None:
            problems.append(f"{metric['ad_variant_id']} confirmed secondary without a value")
        if status == "pending" and value is not None:
            problems.append(f"{metric['ad_variant_id']} pending secondary carries a value")
        if status in {"unavailable", "pending"} and secondary.get("meets_limit") is not None:
            problems.append(f"{metric['ad_variant_id']} claims a limit verdict without settled evidence")
        if value is not None and secondary.get("meets_limit") is None:
            problems.append(f"{metric['ad_variant_id']} settled secondary lacks a limit verdict")
    return problems
