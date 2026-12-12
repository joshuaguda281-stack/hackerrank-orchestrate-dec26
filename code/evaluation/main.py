"""Evaluator entry point.

``python3 -m code.evaluation.main`` audits the scored run end to end and
regenerates ``code/evaluation/evaluation.md`` and
``code/evaluation/usage_report.md`` from the actual run artifacts
(``output.csv``, per-case traces, and the usage tracker).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from code import config  # noqa: E402
from code.data.loader import load_dataset  # noqa: E402
from code.evaluation.evaluator import evaluate_output  # noqa: E402
from code.evaluation.report_writer import (write_evaluation_report,  # noqa: E402
                                           write_usage_report)
from code.utils.logging import log  # noqa: E402
from code.utils.token_tracking import UsageReport  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="audit the scored run")
    parser.add_argument("--output", default=None, help="output.csv to audit")
    parser.add_argument("--input", default=None, help="requests CSV used for the run")
    parser.add_argument("--sample", action="store_true", help="audit the sample run instead")
    args = parser.parse_args(argv)

    output_csv = Path(args.output) if args.output else (
        REPO_OUTPUT if not args.sample else config.REPO_ROOT / "sample_output_generated.csv")
    requests_csv = Path(args.input) if args.input else (
        config.SAMPLE_REQUESTS_CSV if args.sample else config.REQUESTS_CSV)
    if not output_csv.exists():
        raise SystemExit(f"output file not found: {output_csv}; run the agent first")

    ds = load_dataset(requests_csv, sample_mode=args.sample)
    summary = evaluate_output(output_csv, ds, sample_mode=args.sample)
    tracker = UsageReport.load()
    if args.sample:
        tracker.scored_requests = len(ds.requests)
    notes = [
        f"Audited output file: {output_csv}",
        f"Requests file: {requests_csv}",
    ]
    write_evaluation_report(summary, extra_notes=notes)
    write_usage_report(tracker)
    log(f"evaluation complete: {summary.passed}/{summary.cases} cases passed")
    log(f"reports written to {config.EVALUATION_MD} and {config.USAGE_REPORT_MD}")
    return 0 if summary.failed == 0 else 1


REPO_OUTPUT = config.OUTPUT_CSV

if __name__ == "__main__":
    raise SystemExit(main())
