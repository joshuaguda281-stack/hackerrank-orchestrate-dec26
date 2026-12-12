"""Central decision agent: assembles one validated, evidence-cited decision.

The agent never lets templated prose outrun the evidence. Financial arithmetic,
eligibility, caps, and limit checks come from the deterministic analytics
layer; the agent only phrases what those numbers already established, and the
evidence-reference builder cites the exact records behind each claim.
"""
from __future__ import annotations

from .. import schemas
from ..analytics.metrics import PairMetric
from ..data.relationships import delivery_scope_region
from ..retrieval.evidence_retriever import EvidencePackage
from . import creative_agent, experiment_agent
from .brief_agent import interpret_brief
from .performance_agent import analyze


class DecisionAgent:
    """Stateless per-case orchestrator over the deterministic components."""

    def __init__(self, ds, model_client=None) -> None:
        self.ds = ds
        self.model_client = model_client
        experiment_agent.attach_dataset(ds)

    def decide(self, request_row: dict) -> schemas.CaseResult:
        from ..analytics.text_signals import extract_signals
        from . import evidence_agent

        package = evidence_agent.retrieve(self.ds, request_row)
        request = package.request
        brief = interpret_brief(package)
        limit_reasons = [
            pair.ad_limit["reason"] for pair in package.pairs if pair.ad_limit is not None
        ]
        signals = extract_signals(request.question, request.as_of, limit_reasons)
        analysis = analyze(package, self.ds, signals)

        comparison_rows = experiment_agent.build_comparisons(package, analysis, signals)
        creative_rows, creative_refs = creative_agent.build_creative_recommendations(
            package, analysis, signals, self.ds.ad_by_id, comparison_rows)

        allocation_rows = [
            schemas.allocation_row(a.ad_id, a.scope_id, a.allocation_usd)
            for a in analysis.allocation.allocations
        ]
        refs = build_evidence_refs(self.ds, package, analysis, signals, creative_refs)
        rationale = build_rationale(package, analysis, brief.objective_phrase, signals)

        trace = build_trace(package, analysis, brief, signals, request_row,
                            creative_rows, comparison_rows)
        result = schemas.CaseResult(
            case_id=request.case_id,
            allocations=allocation_rows,
            unallocated_budget_usd=analysis.allocation.unallocated_budget_usd,
            decision_metrics=analysis.decision_rows,
            creative_recommendations=creative_rows,
            comparisons=comparison_rows,
            evidence_refs=refs,
            rationale=rationale,
            trace=trace,
        )
        _validate_result(result, package, analysis)
        return result


def _metric_for(metrics: list[PairMetric], ad_id: str, scope_id: str) -> PairMetric | None:
    for metric in metrics:
        if metric.pair.ad_id == ad_id and metric.pair.scope_id == scope_id:
            return metric
    return None


def build_evidence_refs(ds, package: EvidencePackage, analysis, signals, creative_refs) -> list[dict]:
    request = package.request
    refs: list[dict] = []
    metric_phrase = request.secondary_metric.replace("_", " ")
    outcome_phrase = request.success_event.replace("_", " ")

    case_detail = (f"${request.budget_usd:g} budget"
                   + (f", ${signals.arm_price_usd:g} per proposed test arm" if signals.arm_price_usd is not None else "")
                   + (f", one-time ${signals.one_time_fee_usd:g} test fee" if signals.one_time_fee_usd is not None else "")
                   + f", and {request.secondary_limit_pct:g}% {metric_phrase} limit; evidence cutoff {request.as_of}")
    refs.append(schemas.evidence_ref_row(request.case_id, case_detail))

    funded_scopes: list[str] = []
    for alloc in analysis.allocation.allocations:
        if alloc.scope_id not in funded_scopes:
            funded_scopes.append(alloc.scope_id)
    for scope in package.scopes:
        if scope["scope_id"] not in funded_scopes:
            funded_scopes.append(scope["scope_id"])

    for scope_id in funded_scopes:
        scope = ds.scope_by_id[scope_id]
        cap_note = (f"Approved {delivery_scope_region(scope)} "
                    f"{scope.get('platform') or ''} {scope.get('os') or ''}".replace("  ", " ").strip())
        cap_note += (f" scope; spend cap ${scope['max_spend_usd']:g}."
                     if scope.get("max_spend_usd") is not None else " scope.")
        refs.append(schemas.evidence_ref_row(scope_id, cap_note))

    # ad-specific limits that bound the rollout
    cited_limits: set[tuple[str, str]] = set()
    for alloc in analysis.allocation.allocations:
        cited_limits.add((alloc.ad_id, alloc.scope_id))
    for metric in analysis.metrics:
        if metric.ad_cap is not None and metric.ad_cap <= 0:
            cited_limits.add((metric.pair.ad_id, metric.pair.scope_id))
    for metric in analysis.metrics:
        key = (metric.pair.ad_id, metric.pair.scope_id)
        if key not in cited_limits or metric.ad_limit_row is None:
            continue
        limit_row = metric.ad_limit_row
        detail = (f"Signed ${limit_row['max_spend_usd']:g} rollout cap for {metric.pair.ad_id}."
                  if limit_row.get("max_spend_usd") is not None
                  else f"Fulfillment capacity of {limit_row.get('remaining_capacity')} further units for {metric.pair.ad_id}.")
        refs.append(schemas.evidence_ref_row(limit_row["limit_id"], detail))

    # creative and peer citations
    refs.extend(creative_refs)
    cited_ads: set[str] = set()
    for alloc in analysis.allocation.allocations:
        cited_ads.add(alloc.ad_id)
    for metric in analysis.metrics[:1]:
        cited_ads.add(metric.pair.ad_id)
    for ad_id in sorted(cited_ads):
        ad = ds.ad_by_id.get(ad_id)
        if ad is None:
            continue
        copy_head = (ad.get("ad_copy") or "").split(". ")[0].strip()
        detail = f"{ad_id}: current copy opens “{copy_head}”"
        if ad.get("cta"):
            detail += f"; CTA “{ad['cta']}”"
        media_note = "media verified on disk" if ad.get("media_exists") else "no media file present"
        detail += f"; {ad.get('media_kind', 'none')} asset ({media_note})."
        refs.append(schemas.evidence_ref_row(ad_id, detail))

    # per-pair performance citations
    for metric in analysis.metrics:
        pair = metric.pair
        delivery = pair.representative_delivery
        region = delivery_scope_region(metric.scope)
        if delivery is not None:
            refs.append(schemas.evidence_ref_row(
                delivery["delivery_id"],
                f"{pair.ad_id} spent ${pair.spend_usd:g} in the {region} delivery cohort "
                f"({delivery['delivery_date']})."))
        if pair.outcome_reports:
            report = pair.outcome_reports[0]
            refs.append(schemas.evidence_ref_row(
                report["report_id"],
                f"{pair.ad_id} produced {metric.qualifying_outcomes} {outcome_phrase} "
                f"in {metric.scope.get('region') or metric.scope.get('country')}."))
        elif pair.pending_outcome_reports:
            report = pair.pending_outcome_reports[0]
            refs.append(schemas.evidence_ref_row(
                report["report_id"],
                f"{pair.ad_id} outcome report pending; expected {report['settles_on']}."))
        if pair.secondary_reports:
            report = pair.secondary_reports[0]
            refs.append(schemas.evidence_ref_row(
                report["report_id"],
                f"{pair.ad_id} had {metric.secondary_numerator} {metric_phrase.replace(' rate', '')} events "
                f"in {metric.secondary_denominator} reviewed attempts "
                f"({metric.secondary_value:g}% over {report.get('window_days')} days)."))
        elif pair.pending_secondary_reports:
            report = pair.pending_secondary_reports[0]
            refs.append(schemas.evidence_ref_row(
                report["report_id"],
                f"{pair.ad_id} {metric_phrase} report pending; expected {report['settles_on']}."))

    deduped: dict[str, str] = {}
    for ref in refs:
        source_id = ref["source_id"]
        if source_id in deduped:
            deduped[source_id] = f"{deduped[source_id]} Also: {ref['detail']}"
        else:
            deduped[source_id] = ref["detail"]
    return [schemas.evidence_ref_row(source_id, detail)
            for source_id, detail in deduped.items()]


def build_rationale(package, analysis, objective_phrase, signals) -> str:
    request = package.request
    metric_phrase = request.secondary_metric.replace("_", " ")
    outcome_phrase = request.success_event.replace("_", " ")
    parts: list[str] = []

    if analysis.allocation.allocations:
        funded_bits = []
        for alloc in analysis.allocation.allocations:
            metric = _metric_for(analysis.metrics, alloc.ad_id, alloc.scope_id)
            scope = package.request and metric.scope if metric else None
            region = (metric.scope.get("region") or metric.scope.get("country")) if metric else alloc.scope_id
            if request.objective == "net_value" and metric is not None:
                if metric.reservation_price_usd is not None and metric.projected_qualifying_outcomes is not None:
                    value_bit = (f"${metric.primary_value:g} net on the ${metric.reservation_price_usd:g} "
                                 f"reservation ({metric.projected_qualifying_outcomes} projected qualifying "
                                 f"orders at ${metric.contribution_per_order_usd:g} each)")
                else:
                    per_dollar = (metric.primary_value / metric.spend_usd) if metric.spend_usd else None
                    value_bit = (f"${metric.primary_value:g} net contribution"
                                 + (f" (${per_dollar:.2f} per dollar of spend)" if per_dollar else ""))
            elif metric is not None:
                value_bit = (f"${metric.primary_value:g} per {outcome_phrase}"
                             if metric.primary_name == "cost_per_outcome"
                             else f"{metric.primary_value:g} confirmed {outcome_phrase}")
            else:
                value_bit = "eligible performance"
            limit_bit = ""
            if metric is not None and metric.secondary_value is not None:
                limit_bit = (f" and {metric_phrase} at {metric.secondary_value:g}% against the "
                             f"{request.secondary_limit_pct:g}% limit")
            funded_bits.append(f"{alloc.ad_id} in {region} (${alloc.allocation_usd:g}; {value_bit}{limit_bit})")
        parts.append("Book " + "; ".join(funded_bits) + ".")
    elif request.budget_usd <= 0:
        parts.append("The request carries no additional budget, so today's decision is evidence only.")
    elif request.objective == "net_value":
        parts.append(f"No eligible placement clears a positive {objective_phrase} at the cutoff, "
                     "so the budget stays open. ")
    else:
        parts.append(f"No eligible placement clears the {request.secondary_limit_pct:g}% {metric_phrase} "
                     f"limit with settled evidence at the cutoff, so the budget stays open.")

    ranked = sorted(analysis.metrics, key=lambda m: m.rank_key)
    blocked = [m for m in ranked if not m.fundable and m.primary_value is not None]
    if blocked and analysis.allocation.allocations:
        challenger = blocked[0]
        if challenger.meets_limit is False and challenger.secondary_value is not None:
            parts.append(f"Cheaper {challenger.pair.ad_id} misses the "
                         f"{request.secondary_limit_pct:g}% {metric_phrase} limit at "
                         f"{challenger.secondary_value:g}%.")
        elif challenger.meets_limit is None and challenger.secondary_pending_until:
            parts.append(f"{challenger.pair.ad_id} stays unbooked until its {metric_phrase} report "
                         f"settles on {challenger.secondary_pending_until}.")
        elif challenger.ad_cap is not None and challenger.ad_cap <= 0:
            parts.append(f"{challenger.pair.ad_id} is cheaper but its ad-specific cap blocks "
                         "additional spend.")
    for metric in analysis.metrics:
        if metric.meets_limit is None and metric.secondary_pending_until:
            parts.append(f"{metric.pair.ad_id}'s {metric_phrase} report settles "
                         f"{metric.secondary_pending_until}, after this decision window, so its limit "
                         "check stays pending rather than assumed.")
            break

    unallocated = analysis.allocation.unallocated_budget_usd
    if unallocated > 0:
        if analysis.shortlist:
            parts.append(f"Eligible caps bind first, leaving ${unallocated:g} unallocated rather than "
                         "forcing spend onto placements the evidence does not support.")
        else:
            parts.append(f"The full ${unallocated:g} stays unallocated for that reason.")

    if signals.asks_proposed_test:
        parts.append("The proposed two-arm test is a plan for later; today's booking uses only "
                     "evidence settled by the cutoff.")
    for comparison in package.comparisons:
        parts.append(f"Completed comparison {comparison['comparison_id']} is reflected in the "
                     "metrics above and did not by itself justify additional spend.")
    return " ".join(part.strip() for part in parts if part.strip())


def build_trace(package, analysis, brief, signals, request_row, creative_rows, comparison_rows) -> dict:
    request = package.request
    pair_trace = []
    for metric in analysis.metrics:
        pair_trace.append({
            "ad_id": metric.pair.ad_id,
            "scope_id": metric.pair.scope_id,
            "spend_usd": metric.spend_usd,
            "qualifying_outcomes": metric.qualifying_outcomes,
            "primary": {"name": metric.primary_name, "value": metric.primary_value,
                         "status": metric.primary_status},
            "secondary": {"value": metric.secondary_value, "status": metric.secondary_status,
                          "meets_limit": metric.meets_limit,
                          "pending_until": metric.secondary_pending_until},
            "scope_cap": metric.scope_cap,
            "ad_cap": metric.ad_cap,
            "reservation_price_usd": metric.reservation_price_usd,
            "projected_qualifying_outcomes": metric.projected_qualifying_outcomes,
            "contribution_per_order_usd": metric.contribution_per_order_usd,
            "fundable": metric.fundable,
            "notes": metric.notes,
        })
    return {
        "case_id": request.case_id,
        "campaign_id": request.campaign_id,
        "as_of": request.as_of,
        "brief_brand": brief.facts.brand if brief.facts else None,
        "brief_notes": brief.notes,
        "objective": request.objective,
        "objective_phrase": brief.objective_phrase,
        "retrieval_log": package.retrieval_log,
        "ineligible_scope_ids": [s["scope_id"] for s in package.ineligible_scopes],
        "eligible_scope_ids": [s["scope_id"] for s in package.scopes],
        "peer_ad_ids": [a["ad_id"] for a in package.peer_ads],
        "pair_metrics": pair_trace,
        "ranked_fundable": [f"{m.pair.ad_id}/{m.pair.scope_id}" for m in
                            sorted(analysis.shortlist, key=lambda m: m.rank_key)],
        "allocations": [{"ad_id": a.ad_id, "scope_id": a.scope_id,
                         "allocation_usd": a.allocation_usd} for a in analysis.allocation.allocations],
        "unallocated_budget_usd": analysis.allocation.unallocated_budget_usd,
        "skipped_placements": analysis.allocation.skipped,
        "signals": {
            "unit_value_by_ad": signals.unit_value_by_ad,
            "unit_value_effective_on": signals.unit_value_effective_on,
            "arm_price_usd": signals.arm_price_usd,
            "one_time_fee_usd": signals.one_time_fee_usd,
            "result_date": signals.result_date,
            "asks_proposed_test": signals.asks_proposed_test,
            "asks_creative_change": signals.asks_creative_change,
        },
        "creative_recommendations": creative_rows,
        "comparisons": comparison_rows,
        "cutoff_enforced": True,
    }


def _validate_result(result: schemas.CaseResult, package, analysis) -> None:
    request = package.request
    total = round(sum(a["allocation_usd"] for a in result.allocations), 2)
    if total > request.budget_usd + config_eps():
        raise AssertionError(f"{request.case_id}: allocations exceed budget")
    if abs((total + float(result.unallocated_budget_usd)) - request.budget_usd) > config_eps() + 0.02:
        raise AssertionError(f"{request.case_id}: budget does not reconcile")
    for row in result.allocations:
        scope_ids = {s["scope_id"] for s in package.scopes}
        if row["scope"]["scope_id"] not in scope_ids:
            raise AssertionError(f"{request.case_id}: allocation to ineligible scope")
        ad_ids = {a["ad_id"] for a in package.client_ads}
        if row["ad_variant_id"] not in ad_ids:
            raise AssertionError(f"{request.case_id}: allocation to non-client ad")
    row = result.to_csv_row()  # exercises schema validation


def config_eps() -> float:
    from .. import config
    return config.RATE_COMPARE_EPSILON
