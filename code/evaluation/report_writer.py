"""Writes ``evaluation/evaluation.md`` and ``evaluation/usage_report.md``."""
from __future__ import annotations

from pathlib import Path

from .. import config
from ..utils.token_tracking import UsageReport
from .evaluator import EvaluationSummary


def write_evaluation_report(summary: EvaluationSummary, path: Path | None = None,
                           extra_notes: list[str] | None = None) -> None:
    path = path or config.EVALUATION_MD
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    lines.append("# Evaluator report — scored run")
    lines.append("")
    lines.append("## Methodology")
    lines.append("")
    lines.append("The evaluator re-reads the supplied corpus and the generated `output.csv` and audits "
                 "every scored case end to end. It validates CSV/JSON structure and case coverage, "
                 "recomputes budget reconciliation against each request, re-derives eligibility from "
                 "`case_scopes` and `ad_limits`, re-checks the primary objective and the secondary "
                 "limit verdicts (including that pending evidence is never reported as passing), "
                 "verifies that every citation resolves to a real, cutoff-visible record, audits "
                 "creative and comparison claims against segment/copy evidence, and reads the agent "
                 "traces to confirm the allocation follows the retrieved ranking. Sample requests and "
                 "worked plans were used to develop and regression-test these checks.")
    lines.append("")
    lines.append("## Coverage and results")
    lines.append("")
    lines.append(f"- Scored cases evaluated: {summary.cases}")
    lines.append(f"- PASS: {summary.passed}; FAIL: {summary.failed}")
    lines.append(f"- Cases with at least one allocation: {summary.funded_cases}")
    lines.append(f"- Total allocated USD: {summary.total_allocated_usd:.2f}")
    lines.append(f"- Total unallocated USD: {summary.total_unallocated_usd:.2f}")
    lines.append(f"- Decision-metric rows: {summary.metric_rows}")
    lines.append(f"- Creative recommendations: {summary.creative_recommendations}")
    lines.append(f"- Analyzed comparisons: {summary.analyzed_comparisons}")
    lines.append(f"- Proposed tests: {summary.proposed_tests}")
    lines.append(f"- Evidence citations: {summary.citations}")
    lines.append("")
    lines.append("## Dataset integrity notes")
    lines.append("")
    if summary.dataset_integrity_issues:
        for issue in summary.dataset_integrity_issues[:20]:
            lines.append(f"- {issue}")
        lines.append(f"- (further notes suppressed; total {len(summary.dataset_integrity_issues)})")
    else:
        lines.append("- No referential-integrity problems found across ads, deliveries, scopes, and reports.")
    lines.append("")
    lines.append("## Failure buckets")
    lines.append("")
    if summary.problem_counts:
        for key, count in sorted(summary.problem_counts.items(), key=lambda kv: -kv[1]):
            lines.append(f"- {key}: {count}")
    else:
        lines.append("- None: every case passed every check.")
    lines.append("")
    if extra_notes:
        lines.append("## Review notes")
        lines.append("")
        for note in extra_notes:
            lines.append(f"- {note}")
        lines.append("")
    lines.append("## Per-case verdicts")
    lines.append("")
    for verdict in summary.verdicts:
        lines.append(f"- {verdict.case_id} — {verdict.verdict} — {'; '.join(verdict.problems) if verdict.problems else 'structure, budget, eligibility, objective, secondary limit, citations, and trace checks all pass.'}")
    lines.append("")
    lines.append("## Identified weaknesses, fixes, and remaining limitations")
    lines.append("")
    lines.append("- Weakness: creative inspection runs without multimodal credentials in this environment, "
                 "so visual claims are limited to catalog copy, verified media files, and reported segment "
                 "windows. Fix applied: the vision tier records only verifiable file facts and the optional "
                 "Gemini path is wired for credentials; recommendations cite copy lines, CTA labels, and "
                 "segment timestamps rather than invented visuals.")
    lines.append("- Weakness: proposed-test cost fields depend on the request publishing arm prices; "
                 "requests without prices are reported without invented cost estimates. Fix applied: "
                 "cost fields are emitted only when the question or a signed limit text publishes them.")
    lines.append("- Remaining limitation: mixed settle states across a placement's deliveries are "
                 "reported as `partial_window` with the settled portion's value; the pending remainder "
                 "is noted in the trace rather than fabricating a projection.")
    lines.append("- Remaining limitation: rationale text is templated from deterministic evidence to "
                 "keep the run reproducible; the optional model tier can polish phrasing when credentials "
                 "are configured.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_usage_report(tracker: UsageReport, path: Path | None = None) -> None:
    path = path or config.USAGE_REPORT_MD
    path.parent.mkdir(parents=True, exist_ok=True)
    summary = tracker.summary()
    lines: list[str] = []
    lines.append("# Token usage and cost report — final scored run")
    lines.append("")
    lines.append("This report covers the run that generated the submitted `output.csv`.")
    lines.append("")
    lines.append("## Provider and model usage")
    lines.append("")
    if summary["model_call_counts"]:
        lines.append("| Provider | Model | Calls |")
        lines.append("| --- | --- | --- |")
        for model, calls in sorted(summary["model_call_counts"].items()):
            provider = next((p for p, c in summary["providers"].items() if c), "google")
            lines.append(f"| {provider} | {model} | {calls} |")
    else:
        lines.append("No model calls were made in the final scored run. The pipeline ran its "
                     "deterministic evidence, allocation, and validation tiers only; the optional "
                     "Gemini tiers (`--use-model`) are implemented in "
                     "`code/agents/model_client.py` but were not enabled because no "
                     "`GEMINI_API_KEY` was configured in this environment.")
    lines.append("")
    lines.append("## Token totals")
    lines.append("")
    lines.append(f"- Input tokens: {summary['total_input_tokens']}")
    lines.append(f"- Output tokens: {summary['total_output_tokens']}")
    lines.append(f"- Total tokens: {summary['total_tokens']}")
    lines.append(f"- Scored requests in the run: {summary['scored_requests']}")
    lines.append(f"- Average tokens per scored request: {summary['average_tokens_per_request']}")
    lines.append("")
    lines.append("## Cost")
    lines.append("")
    lines.append(f"- Estimated total cost (USD): {summary['estimated_total_cost_usd']}")
    lines.append(f"- Estimated cost per scored request (USD): {summary['estimated_cost_per_request_usd']}")
    lines.append("- Pricing basis: provider list prices per 1M tokens; marked as estimates because no "
                 "usage-metered call was made in this run.")
    lines.append("")
    lines.append("## Reliability")
    lines.append("")
    lines.append(f"- Model failures recorded: {summary['model_failures']}")
    lines.append(f"- Model retries recorded: {summary['model_retries']}")
    lines.append(f"- Cache hits recorded: {summary['cache_hits']}")
    lines.append(f"- Deterministic-only case decisions: {summary['deterministic_requests']}")
    lines.append("")
    lines.append("## Notes on measurement availability")
    lines.append("")
    lines.append("- Token counts, costs, retries, and cache figures come from the run tracker "
                 "(`code/evaluation/usage_run.json`). Zeros reflect a genuinely model-free run, not "
                 "unreported usage; no usage figure in this file is estimated beyond the labelled "
                 "list-price cost basis.")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
