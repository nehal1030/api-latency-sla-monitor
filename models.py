"""Domain models and custom exceptions for the API Latency SLA Monitor."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Union


class ValidationError(Exception):
    """Raised when input files fail syntax, schema, or domain validation."""


@dataclass(frozen=True)
class TelemetryRecord:
    """Single daily telemetry observation for an API endpoint."""

    date: date
    endpoint: str
    p95_ms: float
    error_rate: float


@dataclass(frozen=True)
class SlaBreachRule:
    """Configuration for the sla_breach rule."""

    id: str
    endpoint: str
    type: str
    max_ms: float
    consecutive_days: int
    cooldown_days: int


@dataclass(frozen=True)
class PctSpikeRule:
    """Configuration for the pct_spike rule."""

    id: str
    endpoint: str
    type: str
    window_days: int
    increase_pct: float
    min_baseline_ms: float


@dataclass(frozen=True)
class ErrorBudgetBurnRule:
    """Configuration for the error_budget_burn rule."""

    id: str
    endpoint: str
    type: str
    window_days: int
    max_avg_error_rate: float


@dataclass(frozen=True)
class P95VolatilityRule:
    """Configuration for the p95_volatility rule."""

    id: str
    endpoint: str
    type: str
    window_days: int
    max_range_ms: float


RuleConfig = Union[
    SlaBreachRule,
    PctSpikeRule,
    ErrorBudgetBurnRule,
    P95VolatilityRule,
]


@dataclass(frozen=True)
class Alert:
    """Represents a single triggered SLA alert."""

    date: date
    rule_id: str
    endpoint: str
    message: str
