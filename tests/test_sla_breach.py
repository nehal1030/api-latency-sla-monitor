"""Unit tests for the cooldown-based sla_breach rule."""

from __future__ import annotations

from datetime import date

from models import Alert, SlaBreachRule
from rules import evaluate_sla_breach
from tests.conftest import make_record


def test_sla_breach_fires_on_exact_consecutive_days() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=3,
    )
    records = [
        make_record("2026-09-01", p95_ms=180),
        make_record("2026-09-02", p95_ms=310),
        make_record("2026-09-03", p95_ms=325),
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 3),
            rule_id="1",
            endpoint="/v1/payments",
            message="sla_breach > 300ms (2d)",
        )
    ]


def test_sla_breach_equal_threshold_does_not_breach_and_resets_streak() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=3,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=300),  # equal to max_ms -> not strictly greater
        make_record("2026-09-03", p95_ms=320),
    ]

    assert evaluate_sla_breach(records, rule) == []


def test_sla_breach_missing_calendar_day_resets_consecutive_streak() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=3,
    )
    records = [
        make_record("2026-09-01", p95_ms=320),
        # 2026-09-02 is missing!
        make_record("2026-09-03", p95_ms=320),
        make_record("2026-09-04", p95_ms=320),
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 4),
            rule_id="1",
            endpoint="/v1/payments",
            message="sla_breach > 300ms (2d)",
        )
    ]


def test_sla_breach_continuous_breach_lasting_many_days_re_alerts_after_cooldown() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=3,
    )
    records = [
        make_record(f"2026-09-{day:02d}", p95_ms=350) for day in range(1, 11)
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 5), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 8), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
    ]


def test_sla_breach_cooldown_boundary_after_recovery_and_new_breach() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=4,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=320),  # fires (last_alert=Sep 02)
        make_record("2026-09-03", p95_ms=200),  # recovery resets streak
        make_record("2026-09-04", p95_ms=310),  # new streak=1
        make_record("2026-09-05", p95_ms=320),  # streak=2, elapsed=3 < 4 -> blocked by cooldown
        make_record("2026-09-06", p95_ms=330),  # streak=3, elapsed=4 == 4 -> fires!
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 6), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
    ]


def test_sla_breach_cooldown_days_zero() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=0,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=320),  # streak=2 -> fires
        make_record("2026-09-03", p95_ms=330),  # streak=3 >= 2, elapsed=1 >= 0 -> fires
        make_record("2026-09-04", p95_ms=250),  # recovery resets streak
        make_record("2026-09-05", p95_ms=310),
        make_record("2026-09-06", p95_ms=320),  # streak=2 >= 2, elapsed=3 >= 0 -> fires
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 3), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 6), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
    ]


def test_sla_breach_cooldown_less_than_consecutive_days() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=3,
        cooldown_days=1,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=320),
        make_record("2026-09-03", p95_ms=330),  # streak=3 -> fires Sep 03
        make_record("2026-09-04", p95_ms=340),  # streak=4 >= 3, elapsed=1 >= 1 -> fires Sep 04
        make_record("2026-09-05", p95_ms=350),  # streak=5 >= 3, elapsed=1 >= 1 -> fires Sep 05
        make_record("2026-09-06", p95_ms=200),  # recovery resets streak
        make_record("2026-09-07", p95_ms=310),
        make_record("2026-09-08", p95_ms=320),
        make_record("2026-09-09", p95_ms=330),  # new 3d streak, elapsed=4 >= 1 -> fires Sep 09
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "1", "/v1/payments", "sla_breach > 300ms (3d)"),
        Alert(date(2026, 9, 4), "1", "/v1/payments", "sla_breach > 300ms (3d)"),
        Alert(date(2026, 9, 5), "1", "/v1/payments", "sla_breach > 300ms (3d)"),
        Alert(date(2026, 9, 9), "1", "/v1/payments", "sla_breach > 300ms (3d)"),
    ]


def test_sla_breach_consecutive_days_one() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=1,
        cooldown_days=2,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),  # fires Sep 01
        make_record("2026-09-02", p95_ms=320),  # elapsed=1 < 2 -> suppressed
        make_record("2026-09-03", p95_ms=200),  # recovery resets streak
        make_record("2026-09-04", p95_ms=310),  # elapsed=3 >= 2 -> fires Sep 04
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 1), "1", "/v1/payments", "sla_breach > 300ms (1d)"),
        Alert(date(2026, 9, 4), "1", "/v1/payments", "sla_breach > 300ms (1d)"),
    ]


def test_sla_breach_recovery_and_second_incident_after_cooldown() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=2,
    )
    records = [
        make_record("2026-09-03", p95_ms=325),
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=320),  # fires Sep 02
        make_record("2026-09-04", p95_ms=250),  # recovery resets streak
        make_record("2026-09-06", p95_ms=340),  # fires Sep 06 (elapsed=4 >= 2)
        make_record("2026-09-05", p95_ms=330),  # out of order
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 6), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
    ]


def test_sla_breach_empty_records_returns_empty() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=3,
    )
    assert evaluate_sla_breach([], rule) == []


def test_sla_breach_decimal_latency_just_above_threshold() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=3,
    )
    records = [
        make_record("2026-09-01", p95_ms=300.0),
        make_record("2026-09-02", p95_ms=300.01),
        make_record("2026-09-03", p95_ms=300.01),
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "1", "/v1/payments", "sla_breach > 300ms (2d)")
    ]


def test_sla_breach_max_ms_zero_checks_zero_and_positive_latency() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=0,
        consecutive_days=2,
        cooldown_days=3,
    )
    records = [
        make_record("2026-09-01", p95_ms=0),
        make_record("2026-09-02", p95_ms=0.0),
        make_record("2026-09-03", p95_ms=0.1),
        make_record("2026-09-04", p95_ms=0.5),
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 4), "1", "/v1/payments", "sla_breach > 0ms (2d)")
    ]


def test_sla_breach_insufficient_records_returns_empty() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=3,
        cooldown_days=2,
    )
    records = [
        make_record("2026-09-01", p95_ms=350),
        make_record("2026-09-02", p95_ms=350),
    ]

    assert evaluate_sla_breach(records, rule) == []


def test_sla_breach_exact_cooldown_boundary_for_consecutive_days_one() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=1,
        cooldown_days=2,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),  # fires Sep 01
        make_record("2026-09-02", p95_ms=320),  # elapsed=1 < 2 -> blocked
        make_record("2026-09-03", p95_ms=330),  # elapsed=2 == 2 -> fires Sep 03
        make_record("2026-09-04", p95_ms=200),  # recovery resets streak
        make_record("2026-09-05", p95_ms=340),  # elapsed=2 == 2 -> fires Sep 05
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 1), "1", "/v1/payments", "sla_breach > 300ms (1d)"),
        Alert(date(2026, 9, 3), "1", "/v1/payments", "sla_breach > 300ms (1d)"),
        Alert(date(2026, 9, 5), "1", "/v1/payments", "sla_breach > 300ms (1d)"),
    ]


def test_sla_breach_re_breach_inside_cooldown_recovers_then_qualifies_after_cooldown() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=5,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=320),  # fires Sep 02
        make_record("2026-09-03", p95_ms=200),  # recovery
        make_record("2026-09-04", p95_ms=310),
        make_record("2026-09-05", p95_ms=320),  # streak=2, elapsed=3 < 5 -> blocked
        make_record("2026-09-06", p95_ms=200),  # recovers again while in cooldown
        make_record("2026-09-07", p95_ms=310),  # streak=1, elapsed=5 >= 5
        make_record("2026-09-08", p95_ms=320),  # streak=2, elapsed=6 >= 5 -> fires Sep 08
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 8), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
    ]


def test_sla_breach_missing_date_after_alert_resets_streak_and_preserves_cooldown() -> None:
    rule = SlaBreachRule(
        id="1",
        endpoint="/v1/payments",
        type="sla_breach",
        max_ms=300,
        consecutive_days=2,
        cooldown_days=5,
    )
    records = [
        make_record("2026-09-01", p95_ms=310),
        make_record("2026-09-02", p95_ms=320),  # fires Sep 02
        # 2026-09-03 missing -> streak resets, last_alert_date=Sep 02 preserved
        make_record("2026-09-04", p95_ms=330),  # streak=1
        make_record("2026-09-05", p95_ms=340),  # streak=2, elapsed=3 < 5 -> blocked
        make_record("2026-09-06", p95_ms=350),  # streak=3, elapsed=4 < 5 -> blocked
        make_record("2026-09-07", p95_ms=360),  # streak=4, elapsed=5 == 5 -> fires Sep 07
    ]

    alerts = evaluate_sla_breach(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
        Alert(date(2026, 9, 7), "1", "/v1/payments", "sla_breach > 300ms (2d)"),
    ]
