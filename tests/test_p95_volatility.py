"""Unit tests for the p95_volatility rule."""

from __future__ import annotations

from datetime import date

from models import Alert, P95VolatilityRule
from rules import evaluate_p95_volatility
from tests.conftest import make_record


def test_p95_volatility_fires_on_first_day_exceeding_max_range() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=4,
        max_range_ms=120,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=240),
        make_record("2026-09-02", "/v1/orders", p95_ms=230),
        make_record("2026-09-03", "/v1/orders", p95_ms=245),
        make_record("2026-09-04", "/v1/orders", p95_ms=350),  # 350 - 230 = 120 == max_range_ms
        make_record("2026-09-05", "/v1/orders", p95_ms=200),  # [230,245,350,200] -> 150 > 120 -> fires!
        make_record("2026-09-06", "/v1/orders", p95_ms=210),  # [245,350,200,210] -> 150 > 120 -> no repeat
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 5),
            rule_id="4",
            endpoint="/v1/orders",
            message="p95_volatility > 120ms (4d)",
        )
    ]


def test_p95_volatility_incomplete_window_does_not_fire() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=4,
        max_range_ms=50,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100),
        make_record("2026-09-02", "/v1/orders", p95_ms=500),
        make_record("2026-09-03", "/v1/orders", p95_ms=100),
    ]

    assert evaluate_p95_volatility(records, rule) == []


def test_p95_volatility_re_triggers_after_stabilizing() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=2,
        max_range_ms=50,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),  # range=100 > 50 -> fires
        make_record("2026-09-03", "/v1/orders", p95_ms=190),  # range=10 <= 50 -> resets
        make_record("2026-09-04", "/v1/orders", p95_ms=110),  # range=80 > 50 -> fires again
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "4", "/v1/orders", "p95_volatility > 50ms (2d)"),
        Alert(date(2026, 9, 4), "4", "/v1/orders", "p95_volatility > 50ms (2d)"),
    ]


def test_p95_volatility_exact_equality_does_not_fire() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=3,
        max_range_ms=100,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=250),
        make_record("2026-09-03", "/v1/orders", p95_ms=300),  # 300 - 200 == 100
    ]

    assert evaluate_p95_volatility(records, rule) == []


def test_p95_volatility_just_above_threshold_fires() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=3,
        max_range_ms=100,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=250),
        make_record("2026-09-03", "/v1/orders", p95_ms=300.01),  # range = 100.01 > 100
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "4", "/v1/orders", "p95_volatility > 100ms (3d)")
    ]


def test_p95_volatility_sliding_window_evicts_older_observations() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=2,
        max_range_ms=50,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100),  # evicted by Sep 03
        make_record("2026-09-02", "/v1/orders", p95_ms=100),
        make_record("2026-09-03", "/v1/orders", p95_ms=140),  # [100, 140] -> range 40
        make_record("2026-09-04", "/v1/orders", p95_ms=160),  # [140, 160] -> range 20 <= 50
    ]

    # Without evicting 100, Sep 04 range (160 - 100 = 60 > 50) would falsely fire.
    assert evaluate_p95_volatility(records, rule) == []


def test_p95_volatility_out_of_order_records() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=3,
        max_range_ms=100,
    )
    records = [
        make_record("2026-09-03", "/v1/orders", p95_ms=350),
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=220),
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "4", "/v1/orders", "p95_volatility > 100ms (3d)")
    ]


def test_p95_volatility_missing_calendar_dates_uses_observation_window() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=3,
        max_range_ms=100,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        # 2026-09-02 missing
        make_record("2026-09-04", "/v1/orders", p95_ms=220),
        # 2026-09-05 and 2026-09-06 missing
        make_record("2026-09-07", "/v1/orders", p95_ms=320),  # range = 120 > 100
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 7), "4", "/v1/orders", "p95_volatility > 100ms (3d)")
    ]


def test_p95_volatility_fractional_precision_boundary() -> None:
    # In IEEE-754 binary float: 100.3 - 100.1 == 0.20000000000000284 > 0.2!
    # Exact Decimal evaluation must treat [100.1, 100.3] as exact equality (no alert).
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=2,
        max_range_ms=0.2,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100.1),
        make_record("2026-09-02", "/v1/orders", p95_ms=100.3),     # range == 0.2 -> no alert
        make_record("2026-09-03", "/v1/orders", p95_ms=100.5001),  # range = 0.2001 > 0.2 -> fires
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "4", "/v1/orders", "p95_volatility > 0.2ms (2d)")
    ]


def test_p95_volatility_zero_threshold_and_identical_values() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=2,
        max_range_ms=0,
    )
    identical_records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=250),
        make_record("2026-09-02", "/v1/orders", p95_ms=250),
        make_record("2026-09-03", "/v1/orders", p95_ms=250),
    ]
    assert evaluate_p95_volatility(identical_records, rule) == []

    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),  # range=0 -> no alert
        make_record("2026-09-03", "/v1/orders", p95_ms=201),  # range=1 > 0 -> fires
    ]

    alerts = evaluate_p95_volatility(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "4", "/v1/orders", "p95_volatility > 0ms (2d)")
    ]


def test_p95_volatility_window_size_one_and_empty_records() -> None:
    rule = P95VolatilityRule(
        id="4",
        endpoint="/v1/orders",
        type="p95_volatility",
        window_days=1,
        max_range_ms=0,
    )
    assert evaluate_p95_volatility([], rule) == []

    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100),
        make_record("2026-09-02", "/v1/orders", p95_ms=500),
    ]
    assert evaluate_p95_volatility(records, rule) == []
