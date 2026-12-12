"""Entry point for the scored run.

``python3 code/main.py`` (or ``python3 -m code.main``) regenerates
``output.csv`` at the repository root from ``dataset/marketing_requests.csv``.
See ``code/README.md`` for the evaluator command and packaging steps.
"""
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from code.agent import main
else:
    from .agent import main

if __name__ == "__main__":
    raise SystemExit(main())
