"""Performance evidence accessors (thin, identifier-exact helpers)."""
from __future__ import annotations

from ..data.loader import Dataset
from .evidence_retriever import EvidencePackage, PairEvidence


def campaign_event_names(ds: Dataset, campaign_id: str) -> list[str]:
    return sorted(ds.events_by_campaign.get(campaign_id, set()))


def campaign_secondary_metrics(ds: Dataset, campaign_id: str) -> list[str]:
    return sorted(ds.secondary_metrics_by_campaign.get(campaign_id, set()))


def funnel_stages(ds: Dataset, pair: PairEvidence, as_of: str) -> list[dict]:
    """Visible funnel-stage reports for a pair, used for funnel reasoning."""
    stages: list[dict] = []
    for delivery in pair.deliveries:
        for report in ds.outcome_by_delivery.get(delivery["delivery_id"], []):
            if report["stage"] == "funnel" and str(report["reported_on"]) <= as_of:
                stages.append({**report, "ad_id": pair.ad_id, "scope_id": pair.scope_id})
    return stages


def pair_spend_and_engagement(pair: PairEvidence) -> dict:
    delivery = pair.representative_delivery
    return {
        "spend_usd": round(pair.spend_usd, 2),
        "impressions": pair.impressions,
        "clicks": pair.clicks,
        "interactions": pair.interactions,
        "video_starts": pair.video_starts,
        "deliveries": [d["delivery_id"] for d in pair.deliveries],
        "representative_delivery_id": delivery["delivery_id"] if delivery else None,
        "delivery_date": delivery["delivery_date"] if delivery else None,
    }
