"""Output-contract and evaluation tests over a generated sample run."""
import csv
import json
from pathlib import Path

import pytest

from code import config
from code.agent import run
from code.data.loader import load_dataset
from code.evaluation.evaluator import evaluate_output
from code.utils.serialization import read_output_rows


@pytest.fixture(scope="module")
def sample_output(tmp_path_factory):
    path = tmp_path_factory.mktemp("sample") / "sample_output_generated.csv"
    run(config.RunOptions(requests_csv=config.SAMPLE_REQUESTS_CSV, output_csv=path,
                         sample_mode=True, trace=True))
    return path


def test_header_and_row_count(sample_output):
    rows = read_output_rows(sample_output)
    ds = load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)
    assert len(rows) == len(ds.requests)
    header = list(csv.reader(sample_output.open(encoding="utf-8")))[0]
    assert header == config.OUTPUT_HEADER


def test_json_cells_are_arrays_of_objects(sample_output):
    for row in read_output_rows(sample_output):
        for column in ("allocations_json", "decision_metrics_json",
                       "creative_recommendations_json", "comparisons_json",
                       "evidence_refs_json"):
            payload = json.loads(row[column])
            assert isinstance(payload, list)
            assert all(isinstance(item, dict) for item in payload)


def test_rationale_present_and_specific(sample_output):
    for row in read_output_rows(sample_output):
        assert row["rationale"].strip()
        assert len(row["rationale"]) > 40


def test_case_34_creative_rec_cites_segment_window(sample_output):
    rows = {r["case_id"]: r for r in read_output_rows(sample_output)}
    recs = json.loads(rows["case_34"]["creative_recommendations_json"])
    assert recs and recs[0]["ad_variant_id"] == "ad_13"
    assert recs[0]["source_id"].startswith("video-segment_")
    assert "–" in recs[0]["reference"]


def test_case_636_proposed_test_includes_cost_fields(sample_output):
    rows = {r["case_id"]: r for r in read_output_rows(sample_output)}
    comparisons = json.loads(rows["case_636"]["comparisons_json"])
    proposed = [c for c in comparisons if c["status"] == "proposed"]
    assert proposed
    assert proposed[0]["estimated_cost_usd"] == 50
    assert proposed[0]["available_for_test_usd"] == 60
    assert proposed[0]["fits_budget"] is True
    deferred = [c for c in json.loads(rows["case_637"]["comparisons_json"])
                if c["status"] == "proposed"]
    assert deferred[0]["fits_budget"] is False


def test_evaluator_passes_generated_sample(sample_output):
    ds = load_dataset(config.SAMPLE_REQUESTS_CSV, sample_mode=True)
    summary = evaluate_output(sample_output, ds, sample_mode=True)
    assert summary.failed == 0, [
        (v.case_id, v.problems[:3]) for v in summary.verdicts if not v.passed][:5]
