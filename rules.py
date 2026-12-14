"""Independent rule evaluation algorithms for the API Latency SLA Monitor."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from models import (
    Alert,
    ErrorBudgetBurnRule,
    P95VolatilityRule,
    PctSpikeRule,
    RuleConfig,
    SlaBreachRule,
    TelemetryRecord,
)


def format_number(value: float | int) -> str:
    """Format a numeric threshold cleanly without trailing '.0' or scientific noise."""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    as_float = float(value)
    if as_float.is_integer():
        return str(int(as_float))
    formatted = format(Decimal(str(as_float)), "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted


def evaluate_sla_breach(
    records: list[TelemetryRecord], rule: SlaBreachRule
) -> list[Alert]:
    """Evaluate the sla_breach rule on chronological telemetry for one endpoint.

    An alert fires when p95_ms is strictly greater than rule.max_ms for
    rule.consecutive_days consecutive calendar days and at least rule.cooldown_days
    calendar days have elapsed since the previous alert for this rule.
    Non-breach days (p95_ms <= rule.max_ms) and missing calendar dates reset the
    consecutive breach streak, while last_alert_date is preserved across recovery
    and gaps so cooldown remains enforced.
    """
    ordered = sorted(records, key=lambda r: r.date)
    alerts: list[Alert] = []
    streak = 0
    prev_date: date | None = None
    last_alert_date: date | None = None
    max_ms = Decimal(str(rule.max_ms))

    for record in ordered:
        if prev_date is not None and (record.date - prev_date).days != 1:
            streak = 0

        if Decimal(str(record.p95_ms)) > max_ms:
            streak += 1
        else:
            streak = 0

        cooldown_elapsed = (
            last_alert_date is None
            or (record.date - last_alert_date).days >= rule.cooldown_days
        )
        if streak >= rule.consecutive_days and cooldown_elapsed:
            alerts.append(
                Alert(
                    date=record.date,
                    rule_id=rule.id,
                    endpoint=rule.endpoint,
                    message=(
                        f"sla_breach > {format_number(rule.max_ms)}ms "
                        f"({rule.consecutive_days}d)"
                    ),
                )
            )
            last_alert_date = record.date

        prev_date = record.date

    return alerts


def evaluate_pct_spike(
    records: list[TelemetryRecord], rule: PctSpikeRule
) -> list[Alert]:
    """Evaluate the pct_spike rule on chronological telemetry for one endpoint.

    Uses the previous rule.window_days observations (excluding today) as the
    baseline mean. Fires only on the first day the condition transitions from
    false to true (rising-edge detection).
    """
    ordered = sorted(records, key=lambda r: r.date)
    alerts: list[Alert] = []
    window_days = rule.window_days
    min_baseline_sum = Decimal(str(rule.min_baseline_ms)) * window_days
    increase_pct = Decimal(str(rule.increase_pct))
    prev_active = False

    for idx, record in enumerate(ordered):
        if idx < window_days:
            prev_active = False
            continue

        baseline_window = ordered[idx - window_days : idx]
        baseline_sum = sum(
            (Decimal(str(r.p95_ms)) for r in baseline_window), start=Decimal(0)
        )

        if baseline_sum <= Decimal(0) or baseline_sum < min_baseline_sum:
            condition = False
        else:
            today_p95 = Decimal(str(record.p95_ms))
            # Exact algebraic equivalent of ((today - mean) / mean) * 100 >= increase_pct
            lhs = (today_p95 * window_days - baseline_sum) * Decimal(100)
            rhs = increase_pct * baseline_sum
            condition = lhs >= rhs

        if condition and not prev_active:
            alerts.append(
                Alert(
                    date=record.date,
                    rule_id=rule.id,
                    endpoint=rule.endpoint,
                    message=(
                        f"pct_spike > {format_number(rule.increase_pct)}% "
                        f"({rule.window_days}d)"
                    ),
                )
            )

        prev_active = condition

    return alerts


def evaluate_error_budget_burn(
    records: list[TelemetryRecord], rule: ErrorBudgetBurnRule
) -> list[Alert]:
    """Evaluate the error_budget_burn rule on chronological telemetry for one endpoint.

    Uses the trailing rule.window_days observations (including today). Fires on
    the first day the trailing mean crosses from at-or-below rule.max_avg_error_rate
    to strictly above rule.max_avg_error_rate.
    """
    ordered = sorted(records, key=lambda r: r.date)
    alerts: list[Alert] = []
    window_days = rule.window_days
    max_error_sum = Decimal(str(rule.max_avg_error_rate)) * window_days
    prev_above: bool | None = None

    for idx, record in enumerate(ordered):
        if idx < window_days - 1:
            continue

        window = ordered[idx - window_days + 1 : idx + 1]
        error_sum = sum(
            (Decimal(str(r.error_rate)) for r in window), start=Decimal(0)
        )
        is_above = error_sum > max_error_sum

        if prev_above is False and is_above:
            alerts.append(
                Alert(
                    date=record.date,
                    rule_id=rule.id,
                    endpoint=rule.endpoint,
                    message=(
                        f"error_budget_burn > {format_number(rule.max_avg_error_rate)} "
                        f"({rule.window_days}d)"
                    ),
                )
            )

        prev_above = is_above

    return alerts


def evaluate_p95_volatility(
    records: list[TelemetryRecord], rule: P95VolatilityRule
) -> list[Alert]:
    """Evaluate the p95_volatility rule on chronological telemetry for one endpoint.

    Uses the trailing rule.window_days observations (including today). Fires on
    the first day (max(p95_ms) - min(p95_ms)) becomes strictly greater than
    rule.max_range_ms.
    """
    ordered = sorted(records, key=lambda r: r.date)
    alerts: list[Alert] = []
    window_days = rule.window_days
    max_range = Decimal(str(rule.max_range_ms))
    prev_active = False

    for idx, record in enumerate(ordered):
        if idx < window_days - 1:
            prev_active = False
            continue

        window = ordered[idx - window_days + 1 : idx + 1]
        p95_values = [Decimal(str(r.p95_ms)) for r in window]
        value_range = max(p95_values) - min(p95_values)
        condition = value_range > max_range

        if condition and not prev_active:
            alerts.append(
                Alert(
                    date=record.date,
                    rule_id=rule.id,
                    endpoint=rule.endpoint,
                    message=(
                        f"p95_volatility > {format_number(rule.max_range_ms)}ms "
                        f"({rule.window_days}d)"
                    ),
                )
            )

        prev_active = condition

    return alerts


def evaluate_rule(
    records: list[TelemetryRecord], rule: RuleConfig
) -> list[Alert]:
    """Dispatch evaluation to the appropriate rule algorithm."""
    if isinstance(rule, SlaBreachRule):
        return evaluate_sla_breach(records, rule)
    if isinstance(rule, PctSpikeRule):
        return evaluate_pct_spike(records, rule)
    if isinstance(rule, ErrorBudgetBurnRule):
        return evaluate_error_budget_burn(records, rule)
    if isinstance(rule, P95VolatilityRule):
        return evaluate_p95_volatility(records, rule)
    raise ValueError(f"Unsupported rule type: {type(rule).__name__}")
