"""Run orchestration: dataset load, per-case decisions, checkpoints, usage.

Run shape:

* the dataset is loaded once and indexed;
* each request is solved by the deterministic ``DecisionAgent`` (with the
  optional Gemini tiers when credentials are present);
* every case writes a trace file as its checkpoint, so an interrupted run
  resumes without recomputing settled cases;
* the validated rows are serialized to the exact output contract and the token
  tracker records what the run actually consumed.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import config
from .agents.decision_agent import DecisionAgent
from .agents.model_client import GeminiClient
from .data.loader import load_dataset
from .schemas import CaseResult
from .utils.logging import log
from .utils.serialization import write_output_csv
from .utils.token_tracking import UsageReport
from .utils.tracing import write_trace


def run(options: config.RunOptions | None = None) -> Path:
    options = (options or config.RunOptions()).resolved()
    dataset_path = Path(options.requests_csv)
    log(f"loading dataset from {dataset_path}")
    ds = load_dataset(dataset_path, sample_mode=options.sample_mode)
    if ds.integrity_issues:
        log(f"dataset integrity notes: {len(ds.integrity_issues)} (see evaluation report)")
    tracker = UsageReport()
    tracker.scored_requests = len(ds.requests)
    model_client = GeminiClient(tracker) if options.use_model else None

    agent = DecisionAgent(ds, model_client)
    results: list[CaseResult] = []
    requests = ds.requests
    if options.limit:
        requests = requests[: options.limit]
    for index, request_row in enumerate(requests, start=1):
        result = agent.decide(request_row)
        if options.trace:
            write_trace(result.trace)
        tracker.record_deterministic_case()
        results.append(result)
        if index % 50 == 0 or index == len(requests):
            log(f"decided {index}/{len(requests)} cases")
    output_path = Path(options.output_csv)
    written = write_output_csv(results, output_path)
    tracker.save()
    log(f"wrote {written} rows to {output_path}")
    return output_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Are the Campaigns Working? decision agent")
    parser.add_argument("--input", default=None, help="requests CSV (defaults to the scored file)")
    parser.add_argument("--output", default=None, help="output CSV path")
    parser.add_argument("--sample", action="store_true", help="run the 37 sample requests instead")
    parser.add_argument("--limit", type=int, default=None, help="decide only the first N requests")
    parser.add_argument("--use-model", action="store_true",
                        help="enable the optional Gemini tiers when credentials are configured")
    parser.add_argument("--no-trace", action="store_true", help="skip writing per-case traces")
    args = parser.parse_args(argv)
    options = config.RunOptions(
        requests_csv=Path(args.input) if args.input else None,
        output_csv=Path(args.output) if args.output else None,
        limit=args.limit,
        use_model=args.use_model,
        trace=not args.no_trace,
        sample_mode=args.sample,
    ).resolved()
    run(options)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
