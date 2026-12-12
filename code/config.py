"""Runtime configuration for the December 2026 Orchestrate solution.

All paths resolve relative to the repository checkout root so the solution can
be run from any working directory. Secrets are never stored here; the optional
Gemini integration reads ``GEMINI_API_KEY`` / ``GEMINI_MODEL`` from the
environment (see ``code/.env.example``).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _repo_root() -> Path:
    """Return the repository root that contains ``dataset/`` and ``AGENTS.md``.

    The solution ships inside ``code/`` in the submission ZIP; when it is run
    from a staged archive without the dataset, callers may point
    ``ORCHESTRATE_DATASET_DIR`` at the supplied ``dataset/`` folder.
    """
    here = Path(__file__).resolve()
    for candidate in (here.parent.parent, here.parent, Path.cwd()):
        if (candidate / "dataset" / "marketing_requests.csv").exists():
            return candidate
    env = os.environ.get("ORCHESTRATE_DATASET_DIR")
    if env:
        return Path(env).resolve().parent
    return here.parent.parent


REPO_ROOT = _repo_root()
DATASET_DIR = Path(os.environ.get("ORCHESTRATE_DATASET_DIR", REPO_ROOT / "dataset")).resolve()
MEDIA_DIR = DATASET_DIR / "media"
BRIEF_DIR = DATASET_DIR / "campaign_briefs"

REQUESTS_CSV = DATASET_DIR / "marketing_requests.csv"
SAMPLE_REQUESTS_CSV = DATASET_DIR / "sample_marketing_requests.csv"
SAMPLE_OUTPUT_CSV = DATASET_DIR / "sample_output.csv"
OUTPUT_CSV = REPO_ROOT / "output.csv"

TRACES_DIR = Path(__file__).resolve().parent / "traces"
USAGE_JSON = Path(__file__).resolve().parent / "evaluation" / "usage_run.json"
EVALUATION_MD = Path(__file__).resolve().parent / "evaluation" / "evaluation.md"
USAGE_REPORT_MD = Path(__file__).resolve().parent / "evaluation" / "usage_report.md"

OUTPUT_HEADER = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]

# Tolerances used by the solver and the evaluator.
BUDGET_TOLERANCE_USD = 0.01
RATE_COMPARE_EPSILON = 1e-9

# Model configuration (optional; the deterministic pipeline runs without it).
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
USE_MODEL_FLAG_DEFAULT = False


@dataclass(frozen=True)
class RunOptions:
    """Options for a scored run; ``None`` selects the documented default."""

    requests_csv: Path | None = None
    output_csv: Path | None = None
    limit: int | None = None
    use_model: bool = USE_MODEL_FLAG_DEFAULT
    checkpoint: bool = True
    trace: bool = True
    sample_mode: bool = False

    def resolved(self) -> "RunOptions":
        return RunOptions(
            requests_csv=self.requests_csv or (SAMPLE_REQUESTS_CSV if self.sample_mode
                                               else REQUESTS_CSV),
            output_csv=self.output_csv or (REPO_ROOT / "sample_output_generated.csv"
                                           if self.sample_mode else OUTPUT_CSV),
            limit=self.limit, use_model=self.use_model, checkpoint=self.checkpoint,
            trace=self.trace, sample_mode=self.sample_mode)
