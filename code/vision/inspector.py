"""Creative asset inspection.

The inspector verifies that a creative actually exists on disk, records its
kind and (for videos) its duration and segment windows, and extracts the copy
elements the catalog publishes. It deliberately reports only verifiable file
facts and catalog text: this run has no vision-model credentials, so any visual
content description must come from a multimodal model call (see
``agents/model_client.py``); without one, recommendations cite copy lines,
CTA labels, media filenames and timestamp windows instead of invented visuals.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from ..retrieval.creative_retriever import copy_sentences, media_facts, media_file

_PROBE_CACHE: dict[str, dict] = {}


@dataclass
class CreativeInspection:
    ad_id: str
    media_path: str
    exists: bool
    kind: str
    filename_stem: str = ""
    duration_ms: int | None = None
    sentences: list[str] = field(default_factory=list)
    cta: str | None = None
    notes: list[str] = field(default_factory=list)


def probe_video(path: Path) -> dict:
    key = str(path)
    if key in _PROBE_CACHE:
        return _PROBE_CACHE[key]
    facts: dict = {"duration_ms": None, "width": None, "height": None}
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_streams", "-show_format",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=30, check=True)
        payload = json.loads(result.stdout or "{}")
        fmt = (payload.get("format") or {}).get("duration")
        streams = payload.get("streams") or []
        video_streams = [s for s in streams if s.get("codec_type") == "video"]
        if fmt:
            facts["duration_ms"] = int(float(fmt) * 1000)
        if video_streams:
            facts["width"] = video_streams[0].get("width")
            facts["height"] = video_streams[0].get("height")
    except (OSError, subprocess.SubprocessError, ValueError):
        facts["probe_failed"] = True
    _PROBE_CACHE[key] = facts
    return facts


def inspect_ad(ad: dict) -> CreativeInspection:
    facts = media_facts(ad["media_path"])
    inspection = CreativeInspection(
        ad_id=ad["ad_id"],
        media_path=ad["media_path"],
        exists=bool(facts.get("exists")),
        kind=str(facts.get("kind", "missing")),
        sentences=copy_sentences(ad.get("ad_copy")),
        cta=ad.get("cta"),
    )
    path = media_file(ad["media_path"])
    if path is not None:
        inspection.filename_stem = path.stem
        if inspection.kind == "video":
            probe = probe_video(path)
            inspection.duration_ms = probe.get("duration_ms")
            inspection.notes.append(
                f"video asset verified on disk (duration "
                f"{inspection.duration_ms / 1000:.1f}s)" if inspection.duration_ms
                else "video asset verified on disk")
        else:
            inspection.notes.append("image asset verified on disk")
    else:
        inspection.notes.append("media file missing; copy and reports only")
    return inspection


def segment_window_label(segment: dict) -> str:
    start_ms = int(segment["segment_start_ms"])
    end_ms = int(segment["segment_end_ms"])

    def stamp(ms: int) -> str:
        seconds, ms_rest = divmod(ms, 1000)
        if ms_rest:
            return f"{seconds // 60:02d}:{seconds % 60:02d}.{ms_rest / 100:.0f}".replace(".0", "")
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    return f"{stamp(start_ms)}–{stamp(end_ms)}"


def segment_cta_rate(segment: dict) -> float:
    starts = int(segment["playbacks_at_start"]) or 0
    clicks = int(segment.get("cta_clicks") or 0)
    return 100.0 * clicks / starts if starts else 0.0


def segment_retention(segment: dict) -> float:
    starts = int(segment["playbacks_at_start"]) or 0
    ends = int(segment["playbacks_at_end"]) or 0
    return 100.0 * ends / starts if starts else 0.0
