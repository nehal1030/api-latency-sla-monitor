"""Coordination logic for grouping telemetry and evaluating SLA rules."""

from __future__ import annotations

from collections import defaultdict

from models import Alert, RuleConfig, TelemetryRecord
from rules import evaluate_rule


def group_telemetry_by_endpoint(
    records: list[TelemetryRecord],
) -> dict[str, list[TelemetryRecord]]:
    """Group telemetry records by endpoint and sort each group chronologically."""
    grouped: dict[str, list[TelemetryRecord]] = defaultdict(list)
    for record in records:
        grouped[record.endpoint].append(record)

    for endpoint_records in grouped.values():
        endpoint_records.sort(key=lambda r: r.date)

    return dict(grouped)


def evaluate_all_rules(
    records: list[TelemetryRecord], rules: list[RuleConfig]
) -> list[Alert]:
    """Evaluate every configured rule against its endpoint's chronological telemetry."""
    grouped = group_telemetry_by_endpoint(records)
    alerts: list[Alert] = []

    for rule in rules:
        endpoint_records = grouped.get(rule.endpoint)
        if not endpoint_records:
            continue
        alerts.extend(evaluate_rule(endpoint_records, rule))

    return alerts
