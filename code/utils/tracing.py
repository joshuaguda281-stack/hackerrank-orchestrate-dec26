"""Agent trace writer: one JSON trace per scored case.

The evaluator's reasoning audit reads these traces, so they record what was
retrieved, what was pending, how placements were ranked, and which caps bound
the rollout for every case in the scored run.
"""
from __future__ import annotations

import json
from pathlib import Path

from .. import config


def trace_path(case_id: str) -> Path:
    safe = case_id.replace("/", "_")
    return config.TRACES_DIR / f"{safe}.json"


def write_trace(trace: dict) -> None:
    config.TRACES_DIR.mkdir(parents=True, exist_ok=True)
    trace_path(trace["case_id"]).write_text(
        json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")


def load_trace(case_id: str) -> dict | None:
    path = trace_path(case_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
