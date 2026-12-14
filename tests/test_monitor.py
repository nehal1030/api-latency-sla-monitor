"""Unit and integration tests for monitor coordination and output formatting."""

from __future__ import annotations

from datetime import date
import io

from models import (
    Alert,
    ErrorBudgetBurnRule,
    P95VolatilityRule,
    PctSpikeRule,
    SlaBreachRule,
)
from monitor import evaluate_all_rules
from output import format_alerts, print_alerts, sort_alerts
from rules import format_number
from tests.conftest import make_record


def test_monitor_evaluates_endpoints_independently_and_multiple_rules_per_endpoint() -> None:
    rules = [
        SlaBreachRule("1", "/v1/payments", "sla_breach", 300, 2, 3),
        P95VolatilityRule("4", "/v1/payments", "p95_volatility", 2, 100),
        SlaBreachRule("2", "/v1/orders", "sla_breach", 300, 2, 3),
        SlaBreachRule("3", "/v1/missing", "sla_breach", 100, 1, 1),
    ]
    records = [
        make_record("2026-09-01", "/v1/payments", p95_ms=150),
        make_record("2026-09-02", "/v1/payments", p95_ms=310),
        make_record("2026-09-03", "/v1/payments", p95_ms=320),
        make_record("2026-09-01", "/v1/orders", p95_ms=310),  # only 1 breach day
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
    ]

    alerts = evaluate_all_rules(records, rules)

    assert sort_alerts(alerts) == [
        Alert(
            date=date(2026, 9, 2),
            rule_id="4",
            endpoint="/v1/payments",
            message="p95_volatility > 100ms (2d)",
        ),
        Alert(
            date=date(2026, 9, 3),
            rule_id="1",
            endpoint="/v1/payments",
            message="sla_breach > 300ms (2d)",
        ),
    ]
    assert format_alerts(alerts) == [
        "2026-09-02  4  /v1/payments  p95_volatility > 100ms (2d)",
        "2026-09-03  1  /v1/payments  sla_breach > 300ms (2d)",
    ]


def test_monitor_empty_telemetry_and_empty_rules() -> None:
    rules = [SlaBreachRule("1", "/v1/payments", "sla_breach", 300, 1, 1)]
    records = [make_record("2026-09-01", "/v1/payments", p95_ms=500)]

    assert evaluate_all_rules([], rules) == []
    assert evaluate_all_rules(records, []) == []
    assert evaluate_all_rules([], []) == []


def test_monitor_rule_for_one_endpoint_does_not_trigger_on_other_endpoint_data() -> None:
    rules = [
        SlaBreachRule("1", "/v1/orders", "sla_breach", 100, 1, 0),
        ErrorBudgetBurnRule("2", "/v1/orders", "error_budget_burn", 2, 0.01),
        SlaBreachRule("3", "/v1/other", "sla_breach", 100, 1, 0),
    ]
    records = [
        make_record("2026-09-01", "/v1/payments", p95_ms=999, error_rate=0.9),
        make_record("2026-09-02", "/v1/payments", p95_ms=999, error_rate=0.9),
        make_record("2026-09-01", "/v1/orders", p95_ms=50, error_rate=0.001),
        make_record("2026-09-02", "/v1/orders", p95_ms=50, error_rate=0.001),
    ]

    assert evaluate_all_rules(records, rules) == []


def test_monitor_all_four_rule_types_realistic_and_order_invariant() -> None:
    rules = [
        SlaBreachRule("10", "/v1/payments", "sla_breach", 300, 2, 3),
        PctSpikeRule("2", "/v1/orders", "pct_spike", 3, 25, 200),
        ErrorBudgetBurnRule("3", "/v1/payments", "error_budget_burn", 3, 0.015),
        P95VolatilityRule("4", "/v1/orders", "p95_volatility", 3, 100),
    ]
    chronological_records = [
        # /v1/payments: sla_breach fires Sep 03; error_budget_burn fires Sep 04
        make_record("2026-09-01", "/v1/payments", p95_ms=180, error_rate=0.010),
        make_record("2026-09-02", "/v1/payments", p95_ms=310, error_rate=0.015),
        make_record("2026-09-03", "/v1/payments", p95_ms=320, error_rate=0.020),  # avg=0.015 == threshold
        make_record("2026-09-04", "/v1/payments", p95_ms=250, error_rate=0.025),  # avg=0.020 > 0.015 -> fires
        # /v1/orders: pct_spike AND p95_volatility BOTH fire on Sep 04!
        make_record("2026-09-01", "/v1/orders", p95_ms=200, error_rate=0.005),
        make_record("2026-09-02", "/v1/orders", p95_ms=210, error_rate=0.005),
        make_record("2026-09-03", "/v1/orders", p95_ms=220, error_rate=0.005),
        make_record("2026-09-04", "/v1/orders", p95_ms=350, error_rate=0.005),
        make_record("2026-09-05", "/v1/orders", p95_ms=360, error_rate=0.005),  # suppressed
    ]
    shuffled_records = list(reversed(chronological_records))

    alerts_from_sorted = sort_alerts(evaluate_all_rules(chronological_records, rules))
    alerts_from_shuffled = sort_alerts(evaluate_all_rules(shuffled_records, rules))

    expected_alerts = [
        Alert(date(2026, 9, 3), "10", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 4), "2", "/v1/orders", "pct_spike > 25% (3d)"),
        Alert(date(2026, 9, 4), "3", "/v1/payments", "error_budget_burn > 0.015 (3d)"),
        Alert(date(2026, 9, 4), "4", "/v1/orders", "p95_volatility > 100ms (3d)"),
    ]

    assert alerts_from_sorted == expected_alerts
    assert alerts_from_shuffled == expected_alerts
    assert format_alerts(alerts_from_shuffled) == [
        "2026-09-03  10  /v1/payments  sla_breach > 300ms (2d)",
        "2026-09-04  2   /v1/orders    pct_spike > 25% (3d)",
        "2026-09-04  3   /v1/payments  error_budget_burn > 0.015 (3d)",
        "2026-09-04  4   /v1/orders    p95_volatility > 100ms (3d)",
    ]


def test_output_sorts_by_date_then_rule_id_and_aligns_columns() -> None:
    alerts = [
        Alert(date(2026, 9, 5), "10", "/v1/a", "sla_breach > 100ms (1d)"),
        Alert(date(2026, 9, 5), "2", "/v1/longer-endpoint", "pct_spike > 20% (3d)"),
        Alert(date(2026, 9, 4), "9", "/v1/b", "p95_volatility > 50ms (2d)"),
    ]

    lines = format_alerts(alerts)

    assert lines == [
        "2026-09-04  9   /v1/b                p95_volatility > 50ms (2d)",
        "2026-09-05  2   /v1/longer-endpoint  pct_spike > 20% (3d)",
        "2026-09-05  10  /v1/a                sla_breach > 100ms (1d)",
    ]


def test_print_alerts_outputs_nothing_when_empty() -> None:
    buf = io.StringIO()
    print_alerts([], stream=buf)
    assert buf.getvalue() == ""


def test_format_number_handles_very_small_and_round_values() -> None:
    assert format_number(300) == "300"
    assert format_number(300.0) == "300"
    assert format_number(1000.0) == "1000"
    assert format_number(0.0) == "0"
    assert format_number(0.015) == "0.015"
    assert format_number(1e-5) == "0.00001"
    assert format_number(1e-11) == "0.00000000001"
