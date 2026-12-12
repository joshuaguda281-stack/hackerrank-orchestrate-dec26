"""Evaluator core: audits every scored row against the corpus and traces."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from ..data.loader import Dataset
from ..data.relationships import parse_request
from . import constraint_checks, evidence_checks, reasoning_checks


@dataclass
class CaseVerdict:
    case_id: str
    passed: bool
    problems: list[str] = field(default_factory=list)
    notes: str = ""

    @property
    def verdict(self) -> str:
        return "PASS" if self.passed else "FAIL"


@dataclass
class EvaluationSummary:
    cases: int = 0
    passed: int = 0
    failed: int = 0
    funded_cases: int = 0
    total_allocated_usd: float = 0.0
    total_unallocated_usd: float = 0.0
    metric_rows: int = 0
    creative_recommendations: int = 0
    analyzed_comparisons: int = 0
    proposed_tests: int = 0
    citations: int = 0
    problem_counts: dict[str, int] = field(default_factory=dict)
    dataset_integrity_issues: list[str] = field(default_factory=list)
    verdicts: list[CaseVerdict] = field(default_factory=list)


def _parse_row(row: dict) -> dict:
    parsed = dict(row)
    parsed["allocations"] = json.loads(row["allocations_json"])
    parsed["decision_metrics"] = json.loads(row["decision_metrics_json"])
    parsed["creative_recommendations"] = json.loads(row["creative_recommendations_json"])
    parsed["comparisons"] = json.loads(row["comparisons_json"])
    parsed["evidence_refs"] = json.loads(row["evidence_refs_json"])
    return parsed


def evaluate_output(output_csv: Path, ds: Dataset, sample_mode: bool = False) -> EvaluationSummary:
    summary = EvaluationSummary()
    summary.dataset_integrity_issues = list(ds.integrity_issues)
    with output_csv.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != config.OUTPUT_HEADER:
            raise ValueError(f"header mismatch: {reader.fieldnames}")
        raw_rows = list(reader)

    expected_cases = [r["case_id"] for r in ds.requests]
    output_cases = [r["case_id"] for r in raw_rows]
    base_problems: list[str] = []
    if output_cases != expected_cases:
        if sorted(output_cases) != sorted(expected_cases):
            missing = set(expected_cases) - set(output_cases)
            extra = set(output_cases) - set(expected_cases)
            if missing:
                base_problems.append(f"missing scored cases: {sorted(missing)[:5]}...")
            if extra:
                base_problems.append(f"unexpected cases: {sorted(extra)[:5]}...")
        else:
            base_problems.append("case order differs from the request file")

    valid_ids = evidence_checks.valid_source_ids(ds)
    segment_windows = evidence_checks.build_segment_window_index(ds)

    by_case = {row["case_id"]: row for row in raw_rows}
    for case_id in expected_cases:
        raw = by_case.get(case_id)
        verdict = CaseVerdict(case_id=case_id, passed=True)
        problems = list(base_problems)
        if raw is None:
            problems.append("row missing")
        else:
            try:
                row = _parse_row(raw)
            except json.JSONDecodeError as exc:
                problems.append(f"invalid JSON cell: {exc}")
                row = None
            if row is not None:
                request = parse_request(ds.request_by_case[case_id])
                problems += constraint_checks.budget_checks(row, ds)
                problems += constraint_checks.eligibility_checks(row, ds)
                problems += constraint_checks.secondary_status_checks(row)
                problems += evidence_checks.refs_exist(row["evidence_refs"], valid_ids)
                problems += evidence_checks.cited_records_are_visible(row["evidence_refs"], ds, request.as_of)
                problems += reasoning_checks.objective_alignment_checks(case_id, row, request)
                problems += reasoning_checks.trace_checks(case_id, row)
                for rec in row["creative_recommendations"]:
                    source_id = rec.get("source_id")
                    if source_id and source_id not in valid_ids:
                        problems.append(f"creative rec cites unknown source {source_id}")
                    problems += evidence_checks.timestamp_windows_exist(rec.get("reference"), segment_windows)
                for comparison in row["comparisons"]:
                    if comparison["status"] == "analyzed":
                        if comparison.get("comparison_id") not in ds.ab_by_comparison:
                            problems.append("analyzed comparison id not in ab_tests")
                        if not comparison.get("finding"):
                            problems.append("analyzed comparison lacks a finding")
                    else:
                        for key in ("arms", "varied", "held_fixed", "decision_rule"):
                            if not comparison.get(key):
                                problems.append(f"proposed comparison lacks {key}")
                if row["allocations"]:
                    summary.funded_cases += 1
                    summary.total_allocated_usd += sum(float(a["allocation_usd"]) for a in row["allocations"])
                summary.total_unallocated_usd += float(row["unallocated_budget_usd"])
                summary.metric_rows += len(row["decision_metrics"])
                summary.creative_recommendations += len(row["creative_recommendations"])
                summary.analyzed_comparisons += sum(
                    1 for c in row["comparisons"] if c["status"] == "analyzed")
                summary.proposed_tests += sum(
                    1 for c in row["comparisons"] if c["status"] == "proposed")
                summary.citations += len(row["evidence_refs"])
        verdict.passed = not problems
        verdict.problems = problems
        summary.verdicts.append(verdict)
        summary.cases += 1
        if verdict.passed:
            summary.passed += 1
        else:
            summary.failed += 1
            for problem in problems:
                key = problem.split(":")[0].split(";")[0][:60]
                summary.problem_counts[key] = summary.problem_counts.get(key, 0) + 1
    return summary
