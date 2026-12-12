"""Creative asset retrieval: media paths, file facts, and copy elements."""
from __future__ import annotations

import re
from pathlib import Path

from .. import config


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def media_paths(media_path: str) -> list[str]:
    """All asset paths a catalog row references (some rows list several)."""
    if not media_path:
        return []
    return [part.strip() for part in media_path.replace("\r", "\n").split()
            if "/" in part or "." in part]


def media_file(media_path: str) -> Path | None:
    for candidate in media_paths(media_path):
        path = config.MEDIA_DIR.parent / candidate
        if path.exists():
            return path
    return None


def media_facts(media_path: str) -> dict:
    """Filesystem facts about a creative; never fabricates content details."""
    paths = media_paths(media_path)
    path = media_file(media_path)
    if path is None:
        return {"exists": False, "kind": "missing", "bytes": 0, "asset_count": len(paths)}
    kind = "video" if path.suffix == ".mp4" else "image" if path.suffix in {".jpg", ".png"} else "other"
    return {"exists": True, "kind": kind, "bytes": path.stat().st_size,
            "filename": path.name, "asset_count": len(paths)}


def copy_sentences(ad_copy: str | None) -> list[str]:
    if not ad_copy:
        return []
    parts = [p.strip() for p in _SENTENCE_SPLIT.split(ad_copy.strip()) if p.strip()]
    return parts


def copy_lines(ad_copy: str | None) -> list[str]:
    if not ad_copy:
        return []
    return [line.strip() for line in ad_copy.splitlines() if line.strip()]
