"""Cutoff-aware evidence retrieval for one scored request.

Everything the decision agent is allowed to see is assembled here with exact
identifiers: the case scopes, the campaign's client and peer ads, deliveries
inside eligible scopes, the outcome/secondary reports visible at ``as_of``, the
ad-specific limits in force, completed comparisons whose arms ran on those
deliveries, video segment metrics, and the creative assets themselves. Any
record dated after the cutoff is excluded before it can reach the agent.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .. import config
from ..data.loader import Dataset
from ..data.relationships import Request, parse_request


@dataclass
class PairEvidence:
    """Evidence for one (ad, scope) combination visible at the cutoff."""

    ad_id: str
    scope_id: str
    deliveries: list[dict] = field(default_factory=list)
    spend_usd: float = 0.0
    impressions: int = 0
    clicks: int = 0
    video_starts: int = 0
    interactions: int = 0
    outcome_reports: list[dict] = field(default_factory=list)   # latest visible per delivery
    pending_outcome_reports: list[dict] = field(default_factory=list)
    secondary_reports: list[dict] = field(default_factory=list)
    pending_secondary_reports: list[dict] = field(default_factory=list)
    ad_limit: dict | None = None

    @property
    def representative_delivery(self) -> dict | None:
        if not self.deliveries:
            return None
        return max(self.deliveries, key=lambda d: (str(d["delivery_date"]), str(d["delivery_id"])))


@dataclass
class EvidencePackage:
    request: Request
    brief_text: str
    scopes: list[dict]
    ineligible_scopes: list[dict]
    client_ads: list[dict]
    peer_ads: list[dict]
    pairs: list[PairEvidence]
    comparisons: list[dict[str, Any]] = field(default_factory=list)
    peer_benchmarks: list[dict[str, Any]] = field(default_factory=list)
    video_segments: dict[str, list[dict]] = field(default_factory=dict)
    retrieval_log: list[str] = field(default_factory=list)

    def pair(self, ad_id: str, scope_id: str) -> PairEvidence | None:
        for pair in self.pairs:
            if pair.ad_id == ad_id and pair.scope_id == scope_id:
                return pair
        return None

    def funded_media_pairs(self) -> list[PairEvidence]:
        return [p for p in self.pairs if p.deliveries]


def _visible_report(rows: list[dict], as_of: str) -> list[dict]:
    return [r for r in rows if str(r["reported_on"]) <= as_of]


def _latest_per_delivery(ds: Dataset, delivery_ids: list[str], table_rows, key: str,
                         value: str, as_of: str) -> tuple[list[dict], list[dict]]:
    settled: list[dict] = []
    pending: list[dict] = []
    for delivery_id in delivery_ids:
        rows = [
            r for r in ds.__getattribute__(table_rows).get(delivery_id, [])
            if r[key] == value and str(r["reported_on"]) <= as_of
        ]
        if not rows:
            continue
        latest = max(rows, key=lambda r: str(r["reported_on"]))
        count_field = "count" if key == "event" else "numerator"
        if latest.get(count_field) is None:
            pending.append(latest)
        else:
            settled.append(latest)
    return settled, pending


def build_evidence(ds: Dataset, request_row: dict[str, str]) -> EvidencePackage:
    request = parse_request(request_row)
    as_of = request.as_of
    log: list[str] = []

    client_scopes = ds.scopes_by_case.get(request.case_id, [])
    eligible = [s for s in client_scopes if s["eligible"] == 1]
    ineligible = [s for s in client_scopes if s["eligible"] != 1]
    log.append(f"case scopes: {len(client_scopes)} total, {len(eligible)} eligible, "
               f"{len(ineligible)} ineligible (excluded)")

    client_ads = ds.client_ads(request.campaign_id)
    peer_ads = ds.peer_ads(request.campaign_id)
    client_ad_ids = {a["ad_id"] for a in client_ads}
    log.append(f"campaign ads: {len(client_ads)} client, {len(peer_ads)} peer benchmark")

    pair_map: dict[tuple[str, str], PairEvidence] = {}
    for scope in eligible:
        for delivery in ds.deliveries_by_scope.get(scope["scope_id"], []):
            if str(delivery["delivery_date"]) > as_of:
                log.append(f"delivery {delivery['delivery_id']} after cutoff; excluded")
                continue
            if delivery["ad_id"] not in client_ad_ids:
                continue
            key = (delivery["ad_id"], scope["scope_id"])
            pair = pair_map.setdefault(
                key, PairEvidence(ad_id=delivery["ad_id"], scope_id=scope["scope_id"]))
            pair.deliveries.append(delivery)
            pair.spend_usd += float(delivery["spend_usd"] or 0)
            pair.impressions += int(delivery["impressions"] or 0)
            pair.clicks += int(delivery["clicks"] or 0)
            pair.video_starts += int(delivery.get("video_starts") or 0)
            pair.interactions += int(delivery.get("interactions") or 0)

    pairs_with_reports: list[PairEvidence] = []
    for pair in pair_map.values():
        pair.deliveries.sort(key=lambda d: str(d["delivery_id"]))
        delivery_ids = [d["delivery_id"] for d in pair.deliveries]
        settled, pending = _latest_per_delivery(
            ds, delivery_ids, "outcome_by_delivery", "event", request.success_event, as_of)
        pair.outcome_reports = settled
        pair.pending_outcome_reports = pending
        sec_settled, sec_pending = _latest_per_delivery(
            ds, delivery_ids, "secondary_by_delivery", "metric", request.secondary_metric, as_of)
        pair.secondary_reports = sec_settled
        pair.pending_secondary_reports = sec_pending
        pair.ad_limit = ds.latest_ad_limit(pair.scope_id, pair.ad_id, as_of)
        if settled or pending or sec_settled or sec_pending:
            pairs_with_reports.append(pair)
        else:
            log.append(f"pair {pair.ad_id}/{pair.scope_id} has no visible reports; excluded")
    log.append(f"evidence pairs with visible reports: {len(pairs_with_reports)}")

    # completed comparisons whose arms reference candidate deliveries (client ads only)
    candidate_delivery_ids = {d["delivery_id"] for p in pairs_with_reports for d in p.deliveries}
    comparisons: list[dict[str, Any]] = []
    for comparison_id, rows in sorted(ds.ab_by_comparison.items()):
        rows_visible = [r for r in rows if str(r["reported_on"]) <= as_of]
        if not rows_visible:
            continue
        if not any(r["delivery_id"] in candidate_delivery_ids for r in rows_visible):
            continue
        arm_delivery_ids = [r["delivery_id"] for r in rows_visible]
        if not all(str(ds.delivery_by_id[d]["delivery_date"]) <= as_of for d in arm_delivery_ids):
            log.append(f"comparison {comparison_id} includes post-cutoff delivery; excluded")
            continue
        comparisons.append({
            "comparison_id": comparison_id,
            "rows": rows_visible,
            "arm_delivery_ids": arm_delivery_ids,
            "reported_on": max(str(r["reported_on"]) for r in rows_visible),
        })
    log.append(f"completed comparisons visible: {len(comparisons)}")

    # peer benchmark deliveries (context only, never fundable)
    peer_benchmarks: list[dict[str, Any]] = []
    peer_scope_ids = {s["scope_id"] for s in ds.peer_scopes}
    peer_ad_ids = {a["ad_id"] for a in peer_ads}
    for delivery in ds.deliveries:
        if delivery["ad_id"] in peer_ad_ids and delivery["scope_id"] in peer_scope_ids \
                and str(delivery["delivery_date"]) <= as_of:
            peer_benchmarks.append({
                "delivery": delivery,
                "scope": ds.scope_by_id[delivery["scope_id"]],
                "ad": ds.ad_by_id[delivery["ad_id"]],
            })
    log.append(f"peer benchmark deliveries visible: {len(peer_benchmarks)}")

    video_segments: dict[str, list[dict]] = {}
    for pair in pairs_with_reports:
        for delivery in pair.deliveries:
            segments = [
                s for s in ds.segments_by_delivery.get(delivery["delivery_id"], [])
                if str(s["reported_on"]) <= as_of
            ]
            if segments:
                video_segments[delivery["delivery_id"]] = sorted(
                    segments, key=lambda s: (s["segment_start_ms"], s["segment_report_id"]))

    brief_text = ds.briefs.get(request.campaign_id, "")
    return EvidencePackage(
        request=request,
        brief_text=brief_text,
        scopes=eligible,
        ineligible_scopes=ineligible,
        client_ads=client_ads,
        peer_ads=peer_ads,
        pairs=pairs_with_reports,
        comparisons=comparisons,
        peer_benchmarks=peer_benchmarks,
        video_segments=video_segments,
        retrieval_log=log,
    )
