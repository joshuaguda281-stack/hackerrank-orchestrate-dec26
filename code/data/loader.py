"""Whole-dataset loader with identifier indexes and integrity validation.

The loader reads every supplied input once, builds the joins the challenge
documents specify (case -> scopes -> deliveries -> ads / reports / limits /
tests / segment metrics / media), and records any integrity problems it finds.
Per-case retrieval then works against these indexes; nothing rescans the raw
databases.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import config
from . import database as db


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"required input missing: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _read_briefs(brief_dir: Path) -> dict[str, str]:
    briefs: dict[str, str] = {}
    if not brief_dir.exists():
        return briefs
    for file in sorted(brief_dir.glob("*.md")):
        text = file.read_text(encoding="utf-8")
        campaign_id = None
        for line in text.splitlines():
            if "Campaign ID" in line and "`campaign_" in line:
                campaign_id = line.split("`")[1].strip("`")
                break
        if campaign_id:
            briefs[campaign_id] = text
    return briefs


def _latest(rows: list[dict], date_field: str) -> dict | None:
    visible = [r for r in rows if r.get(date_field)]
    if not visible:
        return None
    return max(visible, key=lambda r: (str(r.get(date_field)), str(r.get("reported_on") or "")))


@dataclass
class Dataset:
    """In-memory, indexed view of the supplied corpus."""

    requests: list[dict[str, str]] = field(default_factory=list)
    request_by_case: dict[str, dict] = field(default_factory=dict)
    briefs: dict[str, str] = field(default_factory=dict)
    ads: list[dict] = field(default_factory=list)
    ads_by_campaign: dict[str, list[dict]] = field(default_factory=dict)
    ad_by_id: dict[str, dict] = field(default_factory=dict)
    scopes: list[dict] = field(default_factory=list)
    scopes_by_case: dict[str, list[dict]] = field(default_factory=dict)
    peer_scopes: list[dict] = field(default_factory=list)
    scope_by_id: dict[str, dict] = field(default_factory=dict)
    deliveries: list[dict] = field(default_factory=list)
    deliveries_by_scope: dict[str, list[dict]] = field(default_factory=dict)
    deliveries_by_ad: dict[str, list[dict]] = field(default_factory=dict)
    delivery_by_id: dict[str, dict] = field(default_factory=dict)
    outcome_reports: list[dict] = field(default_factory=list)
    outcome_by_delivery: dict[str, list[dict]] = field(default_factory=dict)
    secondary_reports: list[dict] = field(default_factory=dict)
    secondary_by_delivery: dict[str, list[dict]] = field(default_factory=dict)
    ad_limits: list[dict] = field(default_factory=list)
    ad_limits_by_scope_ad: dict[tuple[str, str], list[dict]] = field(default_factory=dict)
    ab_tests: list[dict] = field(default_factory=list)
    ab_by_comparison: dict[str, list[dict]] = field(default_factory=dict)
    ab_delivery_index: dict[str, list[dict]] = field(default_factory=dict)
    video_segments: list[dict] = field(default_factory=dict)
    segments_by_delivery: dict[str, list[dict]] = field(default_factory=dict)
    integrity_issues: list[str] = field(default_factory=list)
    events_by_campaign: dict[str, set[str]] = field(default_factory=dict)
    secondary_metrics_by_campaign: dict[str, set[str]] = field(default_factory=dict)

    # -- convenience accessors -------------------------------------------------

    def client_ads(self, campaign_id: str) -> list[dict]:
        return [a for a in self.ads_by_campaign.get(campaign_id, []) if a["ad_source"] == "campaign"]

    def peer_ads(self, campaign_id: str) -> list[dict]:
        return [a for a in self.ads_by_campaign.get(campaign_id, []) if a["ad_source"] == "peer"]

    def latest_outcome(self, delivery_id: str, event: str, as_of: str) -> dict | None:
        """Latest visible outcome report for (delivery, event) at the cutoff."""
        rows = [
            r for r in self.outcome_by_delivery.get(delivery_id, [])
            if r["event"] == event and str(r["reported_on"]) <= as_of
        ]
        return _latest(rows, "reported_on") if rows else None

    def latest_secondary(self, delivery_id: str, metric: str, as_of: str) -> dict | None:
        rows = [
            r for r in self.secondary_by_delivery.get(delivery_id, [])
            if r["metric"] == metric and str(r["reported_on"]) <= as_of
        ]
        return _latest(rows, "reported_on") if rows else None

    def latest_ad_limit(self, scope_id: str, ad_id: str, as_of: str) -> dict | None:
        rows = [
            r for r in self.ad_limits_by_scope_ad.get((scope_id, ad_id), [])
            if str(r["effective_on"]) <= as_of and str(r["reported_on"]) <= as_of
        ]
        return _latest(rows, "effective_on") if rows else None


def _media_paths(media_path: str) -> list[str]:
    """Some catalog rows list several assets separated by newlines/spaces."""
    if not media_path:
        return []
    return [part.strip() for part in media_path.replace("\r", "\n").split() if "/" in part or "." in part]


def _media_exists(media_path: str) -> bool:
    return any((config.MEDIA_DIR.parent / candidate).exists()
               for candidate in _media_paths(media_path))


def _media_kind(media_path: str) -> str:
    paths = _media_paths(media_path)
    for candidate in paths:
        if (config.MEDIA_DIR.parent / candidate).exists():
            return ("video" if candidate.endswith(".mp4")
                    else "image" if candidate.endswith((".jpg", ".png")) else "other")
    return "none"


def load_dataset(requests_csv: Path | None = None,
                 sample_mode: bool = False) -> Dataset:
    """Load the corpus; ``sample_mode`` reads the sample request file instead."""
    requests_csv = Path(requests_csv or (
        config.SAMPLE_REQUESTS_CSV if sample_mode else config.REQUESTS_CSV))
    ds = Dataset()
    ds.requests = _read_csv(requests_csv)
    ds.request_by_case = {r["case_id"]: r for r in ds.requests}
    ds.briefs = _read_briefs(config.BRIEF_DIR)

    # ads + media availability
    ds.ads = db.rows_as_dicts(config.DATASET_DIR / "ads.sqlite", "ads")
    for ad in ds.ads:
        ad["media_paths"] = _media_paths(ad["media_path"])
        ad["media_exists"] = _media_exists(ad["media_path"])
        ad["media_kind"] = _media_kind(ad["media_path"])
    ds.ads_by_campaign = db.group(ds.ads, "campaign_id")
    ds.ad_by_id = {a["ad_id"]: a for a in ds.ads}

    # scopes
    ds.scopes = db.rows_as_dicts(config.DATASET_DIR / "case_scopes.sqlite", "case_scopes")
    client_scopes = [s for s in ds.scopes if s["case_id"]]
    ds.peer_scopes = [s for s in ds.scopes if not s["case_id"]]
    ds.scopes_by_case = db.group(client_scopes, "case_id")
    ds.scope_by_id = {s["scope_id"]: s for s in ds.scopes}

    # deliveries
    ds.deliveries = db.rows_as_dicts(config.DATASET_DIR / "delivery_report.sqlite", "delivery_report")
    ds.deliveries_by_scope = db.group(ds.deliveries, "scope_id")
    ds.deliveries_by_ad = db.group(ds.deliveries, "ad_id")
    ds.delivery_by_id = {d["delivery_id"]: d for d in ds.deliveries}

    # reports
    ds.outcome_reports = db.rows_as_dicts(config.DATASET_DIR / "outcome_reports.sqlite", "outcome_reports")
    ds.outcome_by_delivery = db.group(ds.outcome_reports, "delivery_id")
    ds.secondary_reports = db.rows_as_dicts(config.DATASET_DIR / "secondary_reports.sqlite", "secondary_reports")
    ds.secondary_by_delivery = db.group(ds.secondary_reports, "delivery_id")

    # limits
    ds.ad_limits = db.rows_as_dicts(config.DATASET_DIR / "ad_limits.sqlite", "ad_limits")
    grouped_limits: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in ds.ad_limits:
        grouped_limits[(row["scope_id"], row["ad_id"])].append(row)
    ds.ad_limits_by_scope_ad = dict(grouped_limits)

    # A/B tests
    ds.ab_tests = db.rows_as_dicts(config.DATASET_DIR / "ab_tests.sqlite", "ab_tests")
    ds.ab_by_comparison = db.group(ds.ab_tests, "comparison_id")
    delivery_index: dict[str, list[dict]] = defaultdict(list)
    for row in ds.ab_tests:
        delivery_index[row["delivery_id"]].append(row)
    ds.ab_delivery_index = dict(delivery_index)

    # video segments
    ds.video_segments = db.rows_as_dicts(
        config.DATASET_DIR / "video_segment_metrics.sqlite", "video_segment_metrics")
    ds.segments_by_delivery = db.group(ds.video_segments, "delivery_id")

    # campaign -> observed events/metrics (used for validation and phrasing)
    events: dict[str, set[str]] = defaultdict(set)
    metrics: dict[str, set[str]] = defaultdict(set)
    for report in ds.outcome_reports:
        delivery = ds.delivery_by_id.get(report["delivery_id"])
        if not delivery:
            ds.integrity_issues.append(
                f"outcome report {report['report_id']} references unknown delivery "
                f"{report['delivery_id']}")
            continue
        ad = ds.ad_by_id.get(delivery["ad_id"])
        if ad:
            events[ad["campaign_id"]].add(report["event"])
    for report in ds.secondary_reports:
        delivery = ds.delivery_by_id.get(report["delivery_id"])
        if not delivery:
            ds.integrity_issues.append(
                f"secondary report {report['report_id']} references unknown delivery "
                f"{report['delivery_id']}")
            continue
        ad = ds.ad_by_id.get(delivery["ad_id"])
        if ad:
            metrics[ad["campaign_id"]].add(report["metric"])
    ds.events_by_campaign = dict(events)
    ds.secondary_metrics_by_campaign = dict(metrics)

    # referential integrity of deliveries
    for delivery in ds.deliveries:
        if delivery["ad_id"] not in ds.ad_by_id:
            ds.integrity_issues.append(
                f"delivery {delivery['delivery_id']} references unknown ad {delivery['ad_id']}")
        if delivery["scope_id"] not in ds.scope_by_id:
            ds.integrity_issues.append(
                f"delivery {delivery['delivery_id']} references unknown scope {delivery['scope_id']}")
    return ds
