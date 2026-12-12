"""Creative agent: turns inspected assets and copy into actionable edits.

Every recommendation cites an element that exists in the supplied corpus: an
exact copy sentence from ``ads.ad_copy``, a CTA label, a media asset verified
on disk, or a video segment timestamp window from
``video_segment_metrics``. When multimodal credentials are configured, the
model client's observations are merged in; without them the agent never
describes visuals it has not seen.
"""
from __future__ import annotations

import re

from .. import schemas
from ..analytics.text_signals import TextSignals
from ..retrieval.creative_retriever import media_facts
from ..vision.inspector import segment_cta_rate, segment_window_label
from ..vision.video_analyzer import analyze_video, describe_segment

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "which", "their", "them",
    "before", "after", "once", "into", "your", "you", "are", "was", "has", "have",
    "will", "would", "should", "using", "used", "use", "needs", "need", "wants",
    "want", "each", "when", "what", "where", "how", "its", "it's", "per", "one",
    "only", "also", "then", "they", "not", "but", "all", "any", "out", "off",
    "about", "against", "because", "while", "during", "between", "more", "most",
}
_ORDINALS = ["headline", "first sentence", "second sentence", "third sentence",
              "fourth sentence", "fifth sentence"]


def _question_keywords(question: str) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z'-]{4,}", question.lower())
    return [w for w in dict.fromkeys(words) if w not in _STOPWORDS]


def _element_label(index: int, sentence_count: int) -> str:
    if sentence_count <= 1:
        return "primary copy"
    if index < len(_ORDINALS):
        return _ORDINALS[index] + (" of the copy" if index >= 2 else " of the copy")
    return "primary copy"


def choose_lead_ad(allocations, metrics) -> str | None:
    if allocations:
        return allocations[0].ad_id
    ranked = sorted([m for m in metrics if m.primary_value is not None], key=lambda m: m.rank_key)
    return ranked[0].pair.ad_id if ranked else None


def _copy_recommendation(ad_id: str, ad: dict, signals: TextSignals, question: str,
                        outcome_phrase: str | None = None) -> dict | None:
    sentences = [s for s in (ad.get("ad_copy") or "").split(". ") if s.strip()]
    if not sentences:
        return None
    keywords = _question_keywords(question)
    best_index, best_score = 0, -1
    for index, sentence in enumerate(sentences):
        low = sentence.lower()
        score = sum(1 for kw in keywords if kw in low)
        if score > best_score:
            best_index, best_score = index, score
    target = sentences[best_index].strip().rstrip(".")
    label = _element_label(best_index, len(sentences))
    cue = outcome_phrase if outcome_phrase else (", ".join(keywords[:3]) or "the requested behavior")
    proposed = (f"Replace the {label} with a single instruction that names the measured next step "
                f"({cue}) so the viewer knows exactly what to do.")
    return schemas.creative_recommendation_row(
        ad_variant_id=ad_id,
        element=label,
        proposed_change=proposed,
        reference=target,
        reason="Current copy sentence quoted from the ad catalog.",
        source_id=ad_id,
    )


def _video_recommendation(package, lead_ad: str, ad_by_id) -> tuple[dict | None, list[dict]]:
    segments_by_ad: list[tuple[dict, list[dict]]] = []
    for pair in package.pairs:
        if lead_ad and pair.ad_id != lead_ad and not any(True for _ in [1]):
            pass  # all pairs are inspected; the lead ad is preferred below
        for delivery in pair.deliveries:
            segs = package.video_segments.get(delivery["delivery_id"], [])
            if segs:
                segments_by_ad.append((ad_by_id[pair.ad_id], segs))
    preferred = [item for item in segments_by_ad if item[0]["ad_id"] == lead_ad] or segments_by_ad
    if not preferred:
        return None, []
    ad, segments = preferred[0]
    opening = min(segments, key=lambda s: int(s["segment_start_ms"]))
    later = [s for s in segments if s is not opening]
    if not later:
        return None, []
    best = max(later, key=segment_cta_rate)
    window = segment_window_label(best)
    recommendation = schemas.creative_recommendation_row(
        ad_variant_id=ad["ad_id"],
        element="opening shot",
        proposed_change=f"Open the cut on the segment at {window} and move the current opening after it.",
        reference=window,
        reason=describe_segment(best),
        source_id=best["segment_report_id"],
    )
    refs = [
        {"source_id": best["segment_report_id"],
         "detail": (f"The segment at {window} in the linked video drew "
                    f"{int(best.get('cta_clicks') or 0)} CTA clicks from "
                    f"{int(best['playbacks_at_start'])} playbacks at the segment start.")},
        {"source_id": opening["segment_report_id"],
         "detail": (f"Current opening window {segment_window_label(opening)}: "
                    f"{int(opening.get('cta_clicks') or 0)} CTA clicks from "
                    f"{int(opening['playbacks_at_start'])} playbacks at the segment start.")},
    ]
    return recommendation, refs


def _peer_recommendation(package, signals: TextSignals) -> tuple[dict | None, list[dict]]:
    if not package.peer_ads:
        return None, []
    peer = package.peer_ads[0]
    facts = media_facts(peer["media_path"])
    first_sentence = (peer.get("ad_copy") or "").split(". ")[0].strip()
    lead_client = package.client_ads[0]["ad_id"] if package.client_ads else None
    recommendation = None
    refs: list[dict] = []
    if signals.asks_peer_borrow and lead_client:
        recommendation = schemas.creative_recommendation_row(
            ad_variant_id=lead_client,
            element="delivery copy",
            proposed_change=(f"Test an approved client version of the peer angle "
                             f"({peer['ad_id']}: “{first_sentence}”) without the peer’s separate offer."),
            reference=first_sentence,
            reason="Peer creative inspected from the catalog; benchmark only, never funded.",
            source_id=peer["ad_id"],
        )
        refs.append({"source_id": peer["ad_id"],
                     "detail": f"Peer {peer['brand']} creative; media present: {bool(facts.get('exists'))}."})
        benchmark_delivery = package.peer_benchmarks[0]["delivery"] if package.peer_benchmarks else None
        if benchmark_delivery is not None:
            refs.append({"source_id": benchmark_delivery["delivery_id"],
                         "detail": ("Peer benchmark delivery; different audience/offer, so it cannot "
                                    "set the client's cost per outcome benchmark.")})
    return recommendation, refs


def _wants_copy_edit(question: str) -> bool:
    """True only when the request explicitly asks for a copy/headline edit.

    Generic mentions of "creative" or "test" do not qualify; the question must
    pair a copy element word with an edit/test verb, which is what the worked
    plans respond to.
    """
    lower = question.lower()
    element_words = r"(?:copy|headline|sentence|caption|message)"
    verb_words = r"(?:edit|replace|switch|rewrite|change|draft|write|test|experiment|propose)"
    return bool(re.search(rf"{element_words}\b[^.]*\b{verb_words}", lower)
                or re.search(rf"{verb_words}\b[^.]*\b{element_words}", lower))


def _wants_comparison_followup(comparison_rows) -> bool:
    """A completed multi-element comparison warrants an isolation follow-up rec."""
    return any(row.get("status") == "analyzed" and len(row.get("varied") or []) > 1
               for row in comparison_rows)


def _comparison_recommendation(package, analysis, comparison_rows, ad_by_id) -> dict | None:
    """Keep/extend the winning package when a completed comparison informs the plan."""
    if not comparison_rows:
        return None
    analyzed = [row for row in comparison_rows if row["status"] == "analyzed"]
    if not analyzed:
        return None
    row = analyzed[0]
    varied_labels = row.get("varied") or []
    if len(varied_labels) <= 1:
        # The recorded design already isolates one element; no extra rec needed.
        return None
    funded_ads = {a.ad_id for a in analysis.allocation.allocations}
    lead_ad = sorted(funded_ads)[0] if funded_ads else (
        analysis.metrics[0].pair.ad_id if analysis.metrics else None)
    if lead_ad is None:
        return None
    ad = ad_by_id.get(lead_ad)
    copy_head = (ad.get("ad_copy") or "").split(". ")[0].strip() if ad else ""
    element = " and ".join(varied_labels[:2]) if varied_labels else "creative element"
    asset_note = ""
    if ad is not None:
        stems = [p.rsplit("/", 1)[-1] for p in (ad.get("media_paths") or [])][:2]
        asset_note = f" Assets on file: {', '.join(stems)}." if stems else ""
    return schemas.creative_recommendation_row(
        ad_variant_id=lead_ad,
        element=f"isolated {element} follow-up",
        proposed_change=("The completed comparison changed several elements at once, so run the "
                         "follow-up varying only one of them while holding flavor, caption, offer, "
                         "audience, placement, and arm spend fixed."),
        reference=(asset_note or None) if asset_note else copy_head or None,
        reason=(f"Completed comparison {row['comparison_id']} reported the difference the plan "
                "relies on."),
        source_id=row["comparison_id"],
    )


def build_creative_recommendations(package, analysis, signals: TextSignals,
                                   ad_by_id, comparison_rows) -> tuple[list[dict], list[dict]]:
    recommendations: list[dict] = []
    refs: list[dict] = []
    lead_ad = choose_lead_ad(analysis.allocation.allocations, analysis.metrics)
    wants_creative = (signals.asks_timestamp_reference or signals.asks_new_creative
                      or signals.asks_peer_borrow or _wants_copy_edit(package.request.question)
                      or _wants_comparison_followup(comparison_rows))
    if not wants_creative:
        return recommendations, refs

    video_rec: dict | None = None
    copy_rec: dict | None = None
    if lead_ad:
        ad = ad_by_id.get(lead_ad)
        if ad is not None and ((signals.asks_timestamp_reference and re.search(r"\b(video|opening|segment|shot)\b", package.request.question.lower()))
                               or (signals.asks_proposed_test and ad.get("media_kind") == "video"
                                   and re.search(r"\b(video|opening|segment|shot)\b", package.request.question.lower()))):
            video_rec, video_refs = _video_recommendation(package, lead_ad, ad_by_id)
            refs.extend(video_refs)
        if ad is not None and _wants_copy_edit(package.request.question) and not signals.asks_peer_borrow:
            copy_rec = _copy_recommendation(lead_ad, ad, signals, package.request.question,
                                            package.request.success_event.replace("_", " "))
            if copy_rec:
                refs.append({"source_id": lead_ad,
                             "detail": f"Current copy the recommendation edits: “{(ad.get('ad_copy') or '')[:180]}”."})

    if video_rec:
        recommendations.append(video_rec)
    if copy_rec:
        recommendations.append(copy_rec)

    peer_rec, peer_refs = _peer_recommendation(package, signals)
    if peer_rec:
        recommendations.append(peer_rec)
        refs.extend(peer_refs)

    if signals.asks_new_creative:
        template_ad = ad_by_id.get(lead_ad) if lead_ad else None
        copy_line = (template_ad.get("ad_copy") or "").split(". ")[0].strip() if template_ad else ""
        recommendations.append(schemas.creative_recommendation_row(
            ad_variant_id=None,
            element="new creative brief",
            proposed_change=(f"Produce a new asset that keeps the qualifying outcome in frame, "
                             f"leads with the line “{copy_line}”, and closes on the "
                             f"“{(template_ad.get('cta') or 'primary CTA')}” button."),
            reason="New-creative request; brief and best-performing copy drive the outline.",
            source_id=(template_ad["ad_id"] if template_ad else package.request.campaign_id),
        ))
    elif not recommendations and _wants_comparison_followup(comparison_rows):
        comparison_rec = _comparison_recommendation(package, analysis, comparison_rows, ad_by_id)
        if comparison_rec:
            recommendations.append(comparison_rec)
    return recommendations, refs
