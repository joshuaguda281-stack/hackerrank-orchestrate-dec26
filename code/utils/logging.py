"""Run logging: concise, structured stdout progress for long scored runs."""
from __future__ import annotations

import sys
from datetime import datetime, timezone


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
    sys.stdout.write(f"[{stamp}] {message}\n")
    sys.stdout.flush()
