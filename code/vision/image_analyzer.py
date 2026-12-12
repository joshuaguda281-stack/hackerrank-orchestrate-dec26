"""Image creative analysis (deterministic tier).

Without multimodal credentials this tier reports verifiable facts only: the
asset exists, its kind, filename tokens that describe the scene the client
named, and the catalog copy/CTA. When ``GEMINI_API_KEY`` is configured,
``agents/model_client.py`` adds genuine image understanding on top and the
creative analyzer merges those observations with the deterministic evidence.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..retrieval.creative_retriever import media_file
from .inspector import CreativeInspection, inspect_ad


@dataclass
class ImageAnalysis:
    inspection: CreativeInspection
    scene_tokens: list[str]


_FILENAME_TOKENS = {
    "kit", "family", "safety", "anchoring", "video", "preview", "order", "app",
    "phone", "pickup", "selector", "lifestyle", "product", "gift", "holiday",
}


def analyze_image(ad: dict) -> ImageAnalysis | None:
    inspection = inspect_ad(ad)
    if inspection.kind != "image":
        return None
    tokens = [t for t in inspection.filename_stem.replace("-", " ").replace("_", " ").split()
              if t.lower() in _FILENAME_TOKENS]
    return ImageAnalysis(inspection=inspection, scene_tokens=tokens)


def image_exists(ad: dict) -> bool:
    return media_file(ad.get("media_path") or "") is not None
