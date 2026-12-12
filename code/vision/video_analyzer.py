"""Video creative analysis.

Video understanding in this run combines three verifiable sources: the asset
on disk (existence, duration via ffprobe), the catalog copy/CTA for that ad
variant, and the supplied ``video_segment_metrics`` windows with their
playback and CTA engagement. Timestamps are reported exactly as measured from
the start of the linked original video; no scene content is invented.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .inspector import (CreativeInspection, inspect_ad, segment_cta_rate,
                        segment_retention, segment_window_label)


@dataclass
class VideoAnalysis:
    inspection: CreativeInspection
    segments: list[dict] = field(default_factory=list)
    best_cta_segment: dict | None = None
    opening_segment: dict | None = None


def analyze_video(ad: dict, segments: list[dict]) -> VideoAnalysis | None:
    inspection = inspect_ad(ad)
    if inspection.kind != "video":
        return None
    analysis = VideoAnalysis(inspection=inspection, segments=segments)
    if segments:
        analysis.opening_segment = min(
            segments, key=lambda s: int(s["segment_start_ms"]))
        analysis.best_cta_segment = max(segments, key=segment_cta_rate)
    return analysis


def describe_segment(segment: dict) -> str:
    window = segment_window_label(segment)
    rate = segment_cta_rate(segment)
    starts = int(segment["playbacks_at_start"])
    clicks = int(segment.get("cta_clicks") or 0)
    retention = segment_retention(segment)
    return (f"{window}: {clicks} CTA clicks from {starts} playbacks at the segment start "
            f"({rate:.2f} per 100 starts; {retention:.0f}% reached the segment end)")
