"""Evidence-integrity checks shared by the evaluator."""
from __future__ import annotations

import re

from ..data.loader import Dataset


def valid_source_ids(ds: Dataset) -> set[str]:
    ids: set[str] = set()
    ids.update(r["case_id"] for r in ds.requests)
    ids.update(ds.briefs.keys())
    ids.update(a["ad_id"] for a in ds.ads)
    ids.update(s["scope_id"] for s in ds.scopes)
    ids.update(d["delivery_id"] for d in ds.deliveries)
    ids.update(r["report_id"] for r in ds.outcome_reports)
    ids.update(r["report_id"] for r in ds.secondary_reports)
    ids.update(l["limit_id"] for l in ds.ad_limits)
    ids.update(c for c in ds.ab_by_comparison.keys())
    ids.update(s["segment_report_id"] for s in ds.video_segments)
    return ids


def refs_exist(refs: list[dict], valid_ids: set[str]) -> list[str]:
    problems = []
    seen: set[str] = set()
    for ref in refs:
        source_id = ref.get("source_id")
        if not source_id or source_id not in valid_ids:
            problems.append(f"unknown source_id {source_id!r}")
            continue
        if not str(ref.get("detail") or "").strip():
            problems.append(f"empty detail for {source_id}")
        if source_id in seen:
            problems.append(f"duplicate citation {source_id}")
        seen.add(source_id)
    return problems


_WINDOW_RE = re.compile(r"(\d{2}:\d{2}(?:\.\d)?)[–-](\d{2}:\d{2}(?:\.\d)?)")


def timestamp_windows_exist(reference: str | None, segment_ids_by_label: dict[str, str]) -> list[str]:
    """A cited timestamp window must match a reported segment window exactly."""
    if not reference:
        return []
    problems: list[str] = []
    for match in _WINDOW_RE.finditer(reference):
        window = f"{match.group(1)}–{match.group(2)}"
        if window not in segment_ids_by_label:
            problems.append(f"timestamp window {window} not present in segment metrics")
    return problems


def build_segment_window_index(ds: Dataset) -> dict[str, str]:
    index: dict[str, str] = {}
    for segment in ds.video_segments:
        start_ms = int(segment["segment_start_ms"])
        end_ms = int(segment["segment_end_ms"])

        def stamp(ms: int) -> str:
            seconds, rest = divmod(ms, 1000)
            base = f"{seconds // 60:02d}:{seconds % 60:02d}"
            return base + (f".{rest / 100:.0f}".rstrip("0").rstrip(".") if rest else "")

        index[f"{stamp(start_ms)}–{stamp(end_ms)}"] = segment["segment_report_id"]
    return index


def cited_records_are_visible(refs: list[dict], ds: Dataset, as_of: str) -> list[str]:
    problems: list[str] = []
    report_dates: dict[str, str] = {}
    for report in ds.outcome_reports + ds.secondary_reports:
        report_dates[report["report_id"]] = str(report["reported_on"])
    delivery_dates = {d["delivery_id"]: str(d["delivery_date"]) for d in ds.deliveries}
    limit_dates = {l["limit_id"]: str(l["reported_on"]) for l in ds.ad_limits}
    segment_dates = {s["segment_report_id"]: str(s["reported_on"]) for s in ds.video_segments}
    lookup = {**report_dates, **delivery_dates, **limit_dates, **segment_dates}
    for ref in refs:
        source_id = ref.get("source_id")
        date = lookup.get(source_id or "")
        if date is not None and date > as_of:
            problems.append(f"citation {source_id} is dated after the cutoff")
    return problems
