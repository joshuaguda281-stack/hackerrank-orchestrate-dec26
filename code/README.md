# Are the Campaigns Working? — Solution README

## Overview

This solution is a deterministic marketing decision-support agent that processes
500 scored requests across 30 client campaigns and writes one evidence-cited campaign
plan per row to `output.csv`. It operates fully without a model API key, using
exact SQLite queries and deterministic arithmetic for all budget, eligibility, and
limit decisions. An optional Gemini multimodal tier can be enabled with a
`GEMINI_API_KEY` environment variable.

## Architecture

```
code/
  main.py              # entry point (python3 code/main.py)
  agent.py             # run orchestrator: load → decide → write → save usage
  config.py            # paths, tolerances, model settings
  schemas.py           # typed CaseResult + JSON field validation

  data/
    loader.py          # whole-corpus loader + identifier indexes
    database.py        # read-only cached SQLite access
    relationships.py   # identifier conventions + Request parser
    validation.py      # referential-integrity checks

  retrieval/
    evidence_retriever.py    # cutoff-aware per-case evidence packages
    campaign_retriever.py    # brief parser
    creative_retriever.py    # media-file helpers
    performance_retriever.py # funnel accessor

  analytics/
    text_signals.py    # question-text signal extraction (arm prices, unit values, etc.)
    metrics.py         # primary + secondary metric computation
    eligibility.py     # cap resolution + fundable-pair filter
    allocation.py      # greedy budget allocator
    statistics.py      # A/B comparison arm pooling

  vision/
    inspector.py       # media-file verification + ffprobe facts
    image_analyzer.py  # image inspection (deterministic)
    video_analyzer.py  # video segment analysis

  agents/
    brief_agent.py     # brief interpreter
    evidence_agent.py  # retrieval + audit
    performance_agent.py  # metrics + allocation wrapper
    creative_agent.py  # creative recommendations
    experiment_agent.py  # comparison analysis + proposed tests
    decision_agent.py  # central orchestrator; builds CaseResult
    model_client.py    # optional Gemini client with retry/fallback

  evaluation/
    main.py            # evaluator entry point
    evaluator.py       # row-by-row audit logic
    evidence_checks.py # citation validity
    constraint_checks.py  # budget, eligibility, secondary-limit checks
    reasoning_checks.py   # trace-based reasoning audit
    report_writer.py   # markdown report generator
    evaluation.md      # generated per-case verdicts
    usage_report.md    # generated usage report

  utils/
    logging.py         # timestamped stdout progress
    token_tracking.py  # per-call usage recorder
    tracing.py         # per-case JSON trace writer
    serialization.py   # CSV/JSON I/O

  prompts/             # prompt templates (reference)
  tests/               # pytest test suite
  tools/               # dev harnesses (compare_sample.py)
  requirements.txt
  .env.example
```

## Technologies

- **Python 3.11** (std-lib only for the scored pipeline)
- **SQLite** via the built-in `sqlite3` module
- **pandas-free** — all evidence retrieval uses parameterised SQL + dict lists
- **ffprobe** (system) for video duration facts
- **google-genai** (optional, for the `--use-model` Gemini tier)
- **pytest** for the automated test suite

## Installation

```bash
git clone https://github.com/interviewstreet/hackerrank-orchestrate-december26.git
cd hackerrank-orchestrate-december26
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r code/requirements.txt
```

## Environment configuration

The pipeline runs fully without credentials. To enable the optional Gemini tier:

```bash
cp code/.env.example .env
# edit .env and set GEMINI_API_KEY and GEMINI_MODEL
set -a; source .env; set +a
```

Never commit `.env`.

## Reproduce output.csv

```bash
python3 code/main.py
```

Regenerates `output.csv` at the repository root from
`dataset/marketing_requests.csv`. Runs in under 30 seconds on the sample corpus.
Per-case traces are written to `code/traces/`.

Additional options:

```bash
# sample requests only (37 cases, for development)
python3 code/main.py --sample

# enable the optional Gemini tiers (requires GEMINI_API_KEY)
python3 code/main.py --use-model

# first N requests only
python3 code/main.py --limit 50
```

## Run the evaluator

```bash
python3 -m code.evaluation.main
```

Writes `code/evaluation/evaluation.md` (one verdict per scored case) and
`code/evaluation/usage_report.md`. Re-reads `output.csv` and all per-case
traces; no network or API calls are made.

## Run the automated tests

```bash
python3 -m pytest code/tests -q
```

The suite covers data loading, identifier relationships, cutoff enforcement,
metric computation (including signed-reservation net-value cases), budget
allocation, ad-limit caps, creative recommendations, A/B comparison pooling,
output schema validation, and evaluator self-tests. The 37 worked sample plans
are used as regression gold for metric values and allocations.

## Agent workflow

For each request the agent:

1. Loads the case's eligible scopes and campaign ads (client and peer).
2. Retrieves all deliveries inside eligible scopes dated `<= as_of`.
3. Collects the latest settled and pending outcome/secondary reports per delivery.
4. Resolves the latest ad-specific limits in force.
5. Extracts text signals from the question (signed contribution terms, arm prices, etc.).
6. Computes primary and secondary metrics for every (ad, scope) pair.
7. Checks the secondary limit; pairs with pending or failing limits are excluded.
8. Resolves scope and ad caps; allocates greedily in rank order.
9. Inspects creative assets and video segment metrics for the funded lead ad.
10. Pools completed comparison arms and generates evidence-cited findings.
11. Builds the structured `CaseResult`, validates it against the output schema, and writes the trace.

## Evidence retrieval

The retriever enforces the `as_of` cutoff at every step:

- `delivery_date <= as_of`
- `reported_on <= as_of` for outcome, secondary, and limit rows
- `effective_on <= as_of` for ad limits
- Pending rows (null count/numerator) are never substituted with zero

## Budget allocation logic

Fundable pairs are ranked: ascending `cost_per_outcome`, descending `net_value`
per dollar (or total net value for reservation cases), descending `qualifying_outcomes`.
Each pair takes the minimum of its remaining scope cap, its ad-specific cap, and the
remaining budget. The unallocated remainder is always non-negative and
`allocations_sum + unallocated_budget_usd == budget_usd`.

## Secondary metric protection

A placement is funded only when `secondary.meets_limit is True`.
Pending secondary evidence produces `meets_limit: null` and blocks the placement;
the evaluator flags any funded pair that lacks a confirmed limit pass.

## A/B testing

Completed comparisons are pooled across their arm deliveries. Causal credit for
a single creative element is given only when the recorded design says one element
changed; multi-element comparisons are attributed to the full ad package.
Proposed tests include `estimated_cost_usd`, `available_for_test_usd`, and
`fits_budget` when the question publishes arm prices.

## Evaluation methodology

The evaluator is a separate module that re-audits every row independently of the
agent. It checks CSV structure and case coverage, recomputes budget reconciliation,
re-derives eligibility, re-checks primary/secondary metric verdicts (including
no-pending-evidence-as-pass), verifies citations against the corpus, checks
timestamp windows against `video_segment_metrics`, and reads the per-case agent
traces to confirm the ranked allocation follows the evidence.

## Token usage

The final scored run was fully deterministic — zero model calls, zero tokens, zero
cost. See `code/evaluation/usage_report.md`. The optional `--use-model` path is
wired and documented in `code/agents/model_client.py`.

## Reproducibility

The pipeline is deterministic: same inputs + same code → same `output.csv`.
The SQLite query cache and the data-loading indexes mean no two passes over the
same database.

## Known limitations

- Creative inspection is limited to catalog copy, CTA labels, verified media files,
  and reported segment windows. Visual scene description requires the `--use-model`
  Gemini tier with a valid `GEMINI_API_KEY`.
- Rationale text is templated from deterministic evidence. The optional model tier
  can generate more polished prose when credentials are configured.
- Mixed settle states across a placement's deliveries produce `partial_window` with
  the settled portion's value; the pending remainder is recorded in the trace.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `FileNotFoundError: dataset/marketing_requests.csv` | Run from the repository root or set `ORCHESTRATE_DATASET_DIR` |
| `ImportError: cannot import name 'config' from 'code'` | Use `python3 code/main.py` not `python3 -m code.main` from the wrong CWD |
| Traces missing | Re-run with `--trace` (default on); traces land in `code/traces/` |
| Evaluator says `output file not found` | Run the agent first: `python3 code/main.py` |
