"""Shared pytest fixtures and path configuration."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from models import TelemetryRecord


def make_record(
    date_str: str,
    endpoint: str = "/v1/payments",
    p95_ms: float = 200.0,
    error_rate: float = 0.005,
) -> TelemetryRecord:
    """Create a TelemetryRecord concisely for tests."""
    return TelemetryRecord(
        date=date.fromisoformat(date_str),
        endpoint=endpoint,
        p95_ms=p95_ms,
        error_rate=error_rate,
    )
