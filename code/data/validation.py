"""Dataset validation checks shared by tests and the evaluator."""
from __future__ import annotations

from .. import config
from .loader import Dataset, _read_csv


def validate_request_fields(ds: Dataset) -> list[str]:
    issues: list[str] = []
    required = ["case_id", "campaign_id", "as_of", "budget_usd", "objective",
                "success_event", "secondary_metric", "secondary_operator",
                "secondary_limit_pct"]
    for request in ds.requests:
        for field in required:
            if field not in request or request[field] in (None, ""):
                issues.append(f"{request.get('case_id', '?')} missing {field}")
        if request.get("objective") not in {"cost_per_outcome", "net_value", "max_confirmed_outcomes"}:
            issues.append(f"{request.get('case_id', '?')} unknown objective")
        if request.get("secondary_operator") not in {"<=", ">="}:
            issues.append(f"{request.get('case_id', '?')} unknown secondary operator")
        if request["campaign_id"] not in ds.briefs:
            issues.append(f"{request['case_id']} has no brief for {request['campaign_id']}")
        if request["success_event"] not in ds.events_by_campaign.get(request["campaign_id"], set()):
            issues.append(f"{request['case_id']} success event absent from outcome reports")
        if request["secondary_metric"] not in ds.secondary_metrics_by_campaign.get(request["campaign_id"], set()):
            issues.append(f"{request['case_id']} secondary metric absent from secondary reports")
    return issues


def validate_scope_case_linkage(ds: Dataset) -> list[str]:
    issues: list[str] = []
    # Scope rows reference request cases across the kickoff sample and the
    # scored file together, so both inventories are valid linkage targets.
    case_ids = {r["case_id"] for r in ds.requests}
    if config.SAMPLE_REQUESTS_CSV.exists():
        case_ids |= {r["case_id"] for r in _read_csv(config.SAMPLE_REQUESTS_CSV)}
    for scope in ds.scopes:
        if scope["case_id"] and scope["case_id"] not in case_ids:
            issues.append(f"{scope['scope_id']} references unknown case {scope['case_id']}")
        if scope["case_id"] and scope["eligible"] is None:
            issues.append(f"{scope['scope_id']} client scope without eligibility flag")
    return issues


def validate_media_paths(ds: Dataset) -> list[str]:
    issues: list[str] = []
    for ad in ds.ads:
        if ad["media_path"] and not ad["media_exists"]:
            issues.append(f"{ad['ad_id']} references missing media file {ad['media_path']}")
    return issues


def validate_dates(ds: Dataset) -> list[str]:
    issues: list[str] = []
    for request in ds.requests:
        if request["decision_deadline"] and request["decision_deadline"] < request["as_of"]:
            issues.append(f"{request['case_id']} deadline precedes cutoff")
    return issues


def run_all(ds: Dataset) -> list[str]:
    issues: list[str] = []
    issues += validate_request_fields(ds)
    issues += validate_scope_case_linkage(ds)
    issues += validate_media_paths(ds)
    issues += validate_dates(ds)
    return issues
