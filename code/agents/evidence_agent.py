"""Evidence agent: retrieves and audits the per-case evidence package."""
from __future__ import annotations

from ..data.loader import Dataset
from ..retrieval.evidence_retriever import EvidencePackage, build_evidence


def retrieve(ds: Dataset, request_row: dict) -> EvidencePackage:
    package = build_evidence(ds, request_row)
    audit = audit_package(package)
    package.retrieval_log.extend(audit)
    return package


def audit_package(package: EvidencePackage) -> list[str]:
    request = package.request
    findings: list[str] = []
    if package.brief_text == "":
        findings.append(f"brief missing for {request.campaign_id}")
    if not package.scopes:
        findings.append("no eligible case scopes; nothing can be funded")
    for scope in package.ineligible_scopes:
        findings.append(
            f"scope {scope['scope_id']} ({scope.get('region') or scope.get('country')}) "
            f"excluded as ineligible")
    for pair in package.pairs:
        if pair.pending_outcome_reports:
            dates = ", ".join(sorted(str(r["settles_on"]) for r in pair.pending_outcome_reports))
            findings.append(
                f"{pair.ad_id}/{pair.scope_id} outcome report pending until {dates}; treated as pending, not zero")
        if pair.pending_secondary_reports:
            dates = ", ".join(sorted(str(r["settles_on"]) for r in pair.pending_secondary_reports))
            findings.append(
                f"{pair.ad_id}/{pair.scope_id} secondary report pending until {dates}; limit check withheld")
        if pair.ad_limit is not None and pair.ad_limit.get("max_spend_usd") == 0:
            findings.append(
                f"{pair.ad_id}/{pair.scope_id} blocked by ad limit: {pair.ad_limit['reason']}")
    for comparison in package.comparisons:
        findings.append(
            f"comparison {comparison['comparison_id']} visible (reported {comparison['reported_on']})")
    return findings
