"""Question-text signal extraction.

The scored requests embed decision-specific economics and asks inside the
question prose (for example signed per-unit contributions with an effective
date, per-arm test prices with one-time fees, or an explicit request to propose
a follow-up test). This module extracts those signals deterministically, gates
them on the request cutoff, and exposes intent flags used by the creative and
experiment components. Nothing here invents numbers that are absent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_AD = r"ad_\d+"
_MONEY = r"\$\s?(\d[\d,]*(?:\.\d+)?)"


def _money(text: str) -> float:
    return float(text.replace(",", ""))


@dataclass
class TextSignals:
    unit_value_by_ad: dict[str, float] = field(default_factory=dict)
    unit_value_effective_on: str | None = None
    arm_price_usd: float | None = None
    one_time_fee_usd: float | None = None
    result_date: str | None = None
    asks_proposed_test: bool = False
    asks_creative_change: bool = False
    asks_new_creative: bool = False
    asks_peer_borrow: bool = False
    asks_timestamp_reference: bool = False
    asks_pending_explanation: bool = False
    mentions_comparison: bool = False
    mentions_capacity: bool = False
    reservation_mode: bool = False


_MONTHS = {m.lower(): i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"])}
_MONTHS.update({m[:3].lower(): i for m, i in
                [(k, v) for k, v in list(_MONTHS.items())[:0]] or []})
for name, idx in list(_MONTHS.items()):
    _MONTHS[name[:3]] = idx


def _normalize_date(text: str, as_of: str) -> str | None:
    text = text.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return text
    iso = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if iso:
        return iso.group(0)
    match = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})\b", text)
    if match:
        month = _MONTHS.get(match.group(1).lower())
        if month:
            year = int(as_of[:4])
            candidate = f"{year:04d}-{month:02d}-{int(match.group(2)):02d}"
            if candidate < as_of:
                candidate = f"{year + 1:04d}-{month:02d}-{int(match.group(2)):02d}"
            return candidate
    match = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\b", text)
    if match:
        month = _MONTHS.get(match.group(2).lower())
        if month:
            year = int(as_of[:4])
            return f"{year:04d}-{month:02d}-{int(match.group(1)):02d}"
    return None


def extract_signals(question: str, as_of: str, limit_reasons: list[str] = ()) -> TextSignals:
    signals = TextSignals()
    text = " ".join([question] + list(limit_reasons))
    lower = question.lower()

    effective = re.search(r"effective (?:on )?(\d{4}-\d{2}-\d{2})", question)
    if effective:
        signals.unit_value_effective_on = effective.group(1)

    # "$22 per qualifying unit for ad_09 and $25 for ad_11" and close variants.
    for value, ad in re.findall(rf"{_MONEY}[^.;]{{0,60}}?for\s+({_AD})", question):
        signals.unit_value_by_ad[ad] = _money(value)
    for ad, value in re.findall(rf"({_AD})[^.;]{{0,60}}?{_MONEY}", question):
        signals.unit_value_by_ad.setdefault(ad, _money(value))
    for value, ad in re.findall(rf"{_MONEY}\s+per[^.;]{{0,60}}?({_AD})", question):
        signals.unit_value_by_ad.setdefault(ad, _money(value))
    # drop signals whose stated effective date is still in the future
    if signals.unit_value_effective_on and signals.unit_value_effective_on > as_of:
        signals.unit_value_by_ad = {}

    # One-time setup/readout fees
    for value in re.findall(rf"(?:setup|readout)[^.;]{{0,30}}?{_MONEY}", text, flags=re.I):
        if signals.one_time_fee_usd is None:
            signals.one_time_fee_usd = _money(value)
    for value in re.findall(rf"{_MONEY}[^.;]{{0,20}}?(?:once|one.?time|setup fee|readout fee)", text, flags=re.I):
        if signals.one_time_fee_usd is None:
            signals.one_time_fee_usd = _money(value)
    # by anchoring on the last $X in each sentence fragment, not the first.
    fee_str = str(signals.one_time_fee_usd) if signals.one_time_fee_usd is not None else None
    for m in re.finditer(rf"{_MONEY}(?:[^$.]{{0,40}}?)(?:per arm|each arm|an arm|-per-arm)", text, flags=re.I):
        # Pick the last dollar amount in the full match, not the first
        all_amounts = re.findall(r"\$([\d,]+(?:\.\d+)?)", m.group(0))
        if all_amounts:
            value = all_amounts[-1].replace(",", "")
            if signals.arm_price_usd is None and value != fee_str:
                signals.arm_price_usd = float(value)
    for value in re.findall(rf"{_MONEY}\s?-\s?per-arm", text, flags=re.I):
        signals.arm_price_usd = float(value.replace(",", ""))

    date_phrases: list[str] = []
    date_phrases += re.findall(r"\b(?:by|before|due)\s+([A-Za-z]{3,9}\.?\s+\d{1,2})", question)
    date_phrases += re.findall(r"\b(?:by|before|due)\s+(\d{4}-\d{2}-\d{2})", question)
    date_phrases += re.findall(r"\bneeded\s+by\s+([A-Za-z]{3,9}\.?\s+\d{1,2})", question)
    for phrase in date_phrases:
        normalized = _normalize_date(phrase, as_of)
        if normalized:
            signals.result_date = normalized
            break

    signals.asks_proposed_test = bool(re.search(
        r"\b(propose|experiment|follow-?up|two-arm|test design|draft(?:ed)? a test|draft a controlled test|"
        r"sketch|testable|what to test|isolate|recommend[^.]{0,60}test)\b", lower))
    signals.asks_creative_change = bool(re.search(
        r"\b(creative|copy|headline|sentence|opening|still|edit|caption|message|cta)\b", lower))
    signals.asks_new_creative = bool(re.search(
        r"\b(new creative|new ad brief|brief they could use|make a new)\b", lower))
    signals.asks_peer_borrow = bool(re.search(
        r"\b(peer|benchmark|competitor|borrow|another company|other retailers?)\b", lower))
    signals.asks_timestamp_reference = bool(re.search(
        r"\b(timestamp|opening shot|opening scene|video segment|opening)\b", lower))
    signals.asks_pending_explanation = bool(re.search(r"\b(pending|still coming in|hasn'?t settled|await)\b", lower))
    signals.mentions_comparison = bool(re.search(
        r"\b(comparison|completed test|finished test|a/b|lift|experiment showed|test result)\b", lower))
    signals.mentions_capacity = bool(re.search(r"\b(capacity|stock|slots|appointments|inventory)\b", lower))
    signals.reservation_mode = bool(re.search(r"\b(full-budget alternatives|reservations? are full-budget)\b", lower))
    return signals


def parse_signed_contribution(reason: str | None) -> float | None:
    """Contribution per qualifying order published in a signed limit reason."""
    if not reason:
        return None
    match = re.search(r"Contribution is \$([\d.]+) per qualifying order", reason)
    return float(match.group(1)) if match else None
