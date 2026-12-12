"""Evaluator self-tests: the auditor must catch violations it claims to catch."""
import json

from code import config
from code.data.loader import load_dataset
from code.evaluation import constraint_checks, evidence_checks
from code.evaluation.evaluator import evaluate_output
from code.utils.serialization import read_output_rows, write_output_csv


def _load(tmp_path, mutate=None):
    ds = load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)
    from code.agent import run
    path = tmp_path / "sample.csv"
    run(config.RunOptions(requests_csv=config.SAMPLE_REQUESTS_CSV, output_csv=path,
                          sample_mode=True, trace=True))
    rows = read_output_rows(path)
    if mutate:
        mutate(rows)
    mutated = path.with_name("mutated.csv")
    with mutated.open("w", newline="", encoding="utf-8") as handle:
        import csv as csv_mod
        writer = csv_mod.DictWriter(handle, fieldnames=config.OUTPUT_HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return ds, mutated


def test_budget_overallocation_is_flagged(tmp_path):
    def mutate(rows):
        row = next(r for r in rows if json.loads(r["allocations_json"]))
        allocations = json.loads(row["allocations_json"])
        allocations[0]["allocation_usd"] = float(allocations[0]["allocation_usd"]) + 500
        row["allocations_json"] = json.dumps(allocations)
    ds, mutated = _load(tmp_path, mutate)
    summary = evaluate_output(mutated, ds, sample_mode=True)
    assert summary.failed > 0


def test_fake_citation_is_flagged(tmp_path):
    def mutate(rows):
        row = rows[0]
        refs = json.loads(row["evidence_refs_json"])
        refs.append({"source_id": "secondary-report_999999", "detail": "fabricated"})
        row["evidence_refs_json"] = json.dumps(refs)
    ds, mutated = _load(tmp_path, mutate)
    summary = evaluate_output(mutated, ds, sample_mode=True)
    assert any("unknown source_id" in p for v in summary.verdicts for p in v.problems)


def test_pending_secondary_claim_is_flagged(tmp_path):
    def mutate(rows):
        row = next(r for r in rows if any(
            m["secondary"]["status"] == "pending"
            for m in json.loads(r["decision_metrics_json"])))
        metrics = json.loads(row["decision_metrics_json"])
        for metric in metrics:
            if metric["secondary"]["status"] == "pending":
                metric["secondary"]["meets_limit"] = True
        row["decision_metrics_json"] = json.dumps(metrics)
    ds, mutated = _load(tmp_path, mutate)
    problems = [p for v in evaluate_output(mutated, ds, sample_mode=True).verdicts for p in v.problems]
    assert any("limit verdict without settled evidence" in p for p in problems)


def test_missing_row_is_flagged(tmp_path):
    def mutate(rows):
        rows.pop(0)
    ds, mutated = _load(tmp_path, mutate)
    summary = evaluate_output(mutated, ds, sample_mode=True)
    assert summary.failed > 0


def test_unknown_timestamp_window_is_flagged():
    problems = evidence_checks.timestamp_windows_exist("00:99–01:00", {})
    assert problems
