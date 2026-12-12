"""Brief interpretation agent: turns a campaign brief into decision context."""
from __future__ import annotations

from dataclasses import dataclass

from ..retrieval.campaign_retriever import BriefFacts, parse_brief


@dataclass
class BriefContext:
    facts: BriefFacts | None
    objective_phrase: str
    qualifying_outcome_phrase: str | None
    notes: list[str]


def interpret_brief(package) -> BriefContext:
    request = package.request
    facts = None
    notes: list[str] = []
    if package.brief_text:
        facts = parse_brief(request.campaign_id, package.brief_text)
        if facts.total_budget_usd is not None and facts.total_budget_usd < request.budget_usd:
            notes.append(
                "request budget exceeds the brief total budget; request value governs this decision")
    else:
        notes.append("brief text unavailable; request fields only")
    objective_phrase = _objective_phrase(request.objective, request.success_event)
    return BriefContext(facts=facts, objective_phrase=objective_phrase,
                        qualifying_outcome_phrase=(facts.qualifying_outcome_text
                                                   if facts else None),
                        notes=notes)


def _objective_phrase(objective: str, success_event: str) -> str:
    event_phrase = success_event.replace("_", " ")
    if objective == "cost_per_outcome":
        return f"cost per {event_phrase}"
    if objective == "net_value":
        return f"net contribution from {event_phrase}"
    return f"confirmed {event_phrase} count"
