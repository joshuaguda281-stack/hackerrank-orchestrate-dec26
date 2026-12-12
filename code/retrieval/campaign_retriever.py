"""Campaign brief interpreter.

Extracts the structured facts a brief publishes (campaign id, objective,
qualifying outcome, total budget, testing allowance, deadline wording) so the
decision agent can phrase rationales in the client's own terms. The request
row stays authoritative whenever the two disagree; disagreements are recorded
in the case trace.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class BriefFacts:
    campaign_id: str
    brand: str
    headline: str
    primary_metric_text: str | None
    qualifying_outcome_text: str | None
    total_budget_usd: float | None
    testing_allowance_usd: float | None
    deadline_text: str | None
    body: str


def parse_brief(campaign_id: str, text: str) -> BriefFacts:
    headline = ""
    for line in text.splitlines():
        if line.startswith("# "):
            headline = line[2:].strip()
            break
    brand = headline.split("·")[0].strip() if "·" in headline else headline

    def grab(label: str) -> str | None:
        match = re.search(rf"\*\*{re.escape(label)}\*\*\s*(.+)", text)
        return match.group(1).strip() if match else None

    primary = grab("Primary metric") or None
    qualifying = None
    match = re.search(r"\*\*Qualifying outcome\*\*\s*(.+)", text)
    if match:
        qualifying = match.group(1).strip()

    total = None
    testing = None
    for value, label in re.findall(r"\*\*(Total budget|Testing allowance)\*\*[^$]*USD\s*([\d.]+)", text):
        if label == "Total budget":
            total = float(value) if value and value.replace(".", "").isdigit() else None
    for label, value in re.findall(r"\*\*(Total budget|Testing allowance)\*\*[^$]*USD\s*([\d.]+)", text):
        if label == "Total budget" and total is None:
            total = float(value)
        if label == "Testing allowance":
            testing = float(value)

    deadline = None
    match = re.search(r"\*\*Decision deadline\*\*\s*(.+)", text)
    if match:
        deadline = match.group(1).strip()

    return BriefFacts(
        campaign_id=campaign_id,
        brand=brand,
        headline=headline,
        primary_metric_text=primary,
        qualifying_outcome_text=qualifying,
        total_budget_usd=total,
        testing_allowance_usd=testing,
        deadline_text=deadline,
        body=text,
    )
