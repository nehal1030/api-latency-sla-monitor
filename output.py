"""Alert sorting and exact CLI output formatting."""

from __future__ import annotations

import sys
from typing import TextIO

from models import Alert


def _rule_id_sort_key(rule_id: str) -> tuple[int, int, str]:
    """Sort numeric rule IDs numerically ('2' before '10') and others lexicographically."""
    if rule_id.isdigit():
        return (0, int(rule_id), rule_id)
    return (1, 0, rule_id)


def sort_alerts(alerts: list[Alert]) -> list[Alert]:
    """Sort alerts by date ascending, then by rule ID ascending."""
    return sorted(
        alerts,
        key=lambda alert: (alert.date, _rule_id_sort_key(alert.rule_id)),
    )


def format_alerts(alerts: list[Alert]) -> list[str]:
    """Sort and format alerts into aligned output lines."""
    if not alerts:
        return []

    ordered = sort_alerts(alerts)
    id_width = max(len(alert.rule_id) for alert in ordered)
    endpoint_width = max(len(alert.endpoint) for alert in ordered)

    return [
        (
            f"{alert.date.isoformat()}  "
            f"{alert.rule_id:<{id_width}}  "
            f"{alert.endpoint:<{endpoint_width}}  "
            f"{alert.message}"
        )
        for alert in ordered
    ]


def print_alerts(alerts: list[Alert], stream: TextIO | None = None) -> None:
    """Print formatted alerts to stdout (or nothing when no alerts fired)."""
    lines = format_alerts(alerts)
    if not lines:
        return

    target = stream if stream is not None else sys.stdout
    for line in lines:
        print(line, file=target)
