"""Unit tests for the error_budget_burn rule."""

from __future__ import annotations

from datetime import date

from models import Alert, ErrorBudgetBurnRule
from rules import evaluate_error_budget_burn
from tests.conftest import make_record


def test_error_budget_burn_fires_only_on_first_crossing_including_today() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=3,
        max_avg_error_rate=0.015,
    )
    records = [
        make_record("2026-09-01", error_rate=0.010),
        make_record("2026-09-02", error_rate=0.015),
        # 3d avg = (0.010+0.015+0.020)/3 = 0.015 -> equal, NOT strictly above
        make_record("2026-09-03", error_rate=0.020),
        # 3d avg = (0.015+0.020+0.020)/3 = 0.01833 > 0.015 -> fires!
        make_record("2026-09-04", error_rate=0.020),
        # 3d avg = (0.020+0.020+0.025)/3 = 0.02167 > 0.015 -> stays above, no repeat
        make_record("2026-09-05", error_rate=0.025),
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 4),
            rule_id="3",
            endpoint="/v1/payments",
            message="error_budget_burn > 0.015 (3d)",
        )
    ]


def test_error_budget_burn_ieee754_exact_equality_does_not_fire() -> None:
    # In IEEE-754 float: (0.01 + 0.01 + 0.025) / 3 == 0.015000000000000001 > 0.015!
    # Exact Decimal evaluation must treat 0.045 / 3 == 0.015 as at-threshold (no alert).
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=3,
        max_avg_error_rate=0.015,
    )
    records = [
        make_record("2026-09-01", error_rate=0.01),
        make_record("2026-09-02", error_rate=0.01),
        make_record("2026-09-03", error_rate=0.025),
    ]

    assert evaluate_error_budget_burn(records, rule) == []


def test_error_budget_burn_just_above_threshold_fires() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=3,
        max_avg_error_rate=0.015,
    )
    records = [
        make_record("2026-08-31", error_rate=0.015),
        make_record("2026-09-01", error_rate=0.015),
        make_record("2026-09-02", error_rate=0.015),     # prev window avg == 0.015
        make_record("2026-09-03", error_rate=0.015001),  # crosses strictly above -> fires
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 3),
            rule_id="3",
            endpoint="/v1/payments",
            message="error_budget_burn > 0.015 (3d)",
        )
    ]


def test_error_budget_burn_first_complete_window_already_above_does_not_fire() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=3,
        max_avg_error_rate=0.015,
    )
    records = [
        make_record("2026-09-01", error_rate=0.030),
        make_record("2026-09-02", error_rate=0.030),
        # First complete window avg = 0.030 > 0.015, with NO prior at-or-below window
        make_record("2026-09-03", error_rate=0.030),
        make_record("2026-09-04", error_rate=0.040),
    ]

    assert evaluate_error_budget_burn(records, rule) == []


def test_error_budget_burn_first_window_above_then_recovers_and_crosses() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=2,
        max_avg_error_rate=0.010,
    )
    records = [
        make_record("2026-09-01", error_rate=0.020),
        make_record("2026-09-02", error_rate=0.020),  # first complete window > 0.010 -> no crossing
        make_record("2026-09-03", error_rate=0.000),  # avg = 0.010 <= 0.010 -> establishes baseline
        make_record("2026-09-04", error_rate=0.030),  # avg = 0.015 > 0.010 -> genuine crossing!
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 4), "3", "/v1/payments", "error_budget_burn > 0.01 (2d)")
    ]


def test_error_budget_burn_incomplete_window_does_not_fire() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=4,
        max_avg_error_rate=0.015,
    )
    records = [
        make_record("2026-09-01", error_rate=0.5),
        make_record("2026-09-02", error_rate=0.5),
        make_record("2026-09-03", error_rate=0.5),
    ]

    assert evaluate_error_budget_burn(records, rule) == []


def test_error_budget_burn_fires_again_after_dropping_at_or_below_threshold() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=2,
        max_avg_error_rate=0.010,
    )
    records = [
        make_record("2026-08-31", error_rate=0.005),
        make_record("2026-09-01", error_rate=0.010),  # avg=0.0075 <= 0.010
        make_record("2026-09-02", error_rate=0.020),  # avg=0.015 > 0.010 -> fires (1st crossing)
        make_record("2026-09-03", error_rate=0.000),  # avg=0.010 <= 0.010 -> resets
        make_record("2026-09-04", error_rate=0.030),  # avg=0.015 > 0.010 -> fires again
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 2), "3", "/v1/payments", "error_budget_burn > 0.01 (2d)"),
        Alert(date(2026, 9, 4), "3", "/v1/payments", "error_budget_burn > 0.01 (2d)"),
    ]


def test_error_budget_burn_sliding_window_evicts_old_high_errors() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=2,
        max_avg_error_rate=0.0125,
    )
    records = [
        make_record("2026-09-01", error_rate=0.025),
        make_record("2026-09-02", error_rate=0.000),   # avg = 0.0125 == threshold
        make_record("2026-09-03", error_rate=0.025),   # evicts Sep 01 -> avg = 0.0125
        make_record("2026-09-04", error_rate=0.0001),  # avg = 0.01255 > 0.0125 -> fires
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 4), "3", "/v1/payments", "error_budget_burn > 0.0125 (2d)")
    ]


def test_error_budget_burn_out_of_order_records() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=3,
        max_avg_error_rate=0.015,
    )
    records = [
        make_record("2026-09-03", error_rate=0.030),
        make_record("2026-09-01", error_rate=0.010),
        make_record("2026-08-31", error_rate=0.010),
        make_record("2026-09-02", error_rate=0.015),  # Sep 02 avg=0.0117 <= 0.015; Sep 03 avg=0.0183
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "3", "/v1/payments", "error_budget_burn > 0.015 (3d)")
    ]


def test_error_budget_burn_missing_calendar_dates_uses_observation_window() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=3,
        max_avg_error_rate=0.02,
    )
    records = [
        make_record("2026-08-30", error_rate=0.01),
        make_record("2026-09-01", error_rate=0.01),
        # 2026-09-02 missing
        make_record("2026-09-04", error_rate=0.02),  # avg = 0.04/3 <= 0.02
        # 2026-09-05 and 2026-09-06 missing
        make_record("2026-09-07", error_rate=0.04),  # avg = 0.07/3 = 0.0233 > 0.02 -> fires
    ]

    alerts = evaluate_error_budget_burn(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 7), "3", "/v1/payments", "error_budget_burn > 0.02 (3d)")
    ]


def test_error_budget_burn_threshold_zero_and_one() -> None:
    zero_rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=2,
        max_avg_error_rate=0.0,
    )
    all_zero_records = [
        make_record("2026-09-01", error_rate=0.0),
        make_record("2026-09-02", error_rate=0.0),
        make_record("2026-09-03", error_rate=0.0),
    ]
    assert evaluate_error_budget_burn(all_zero_records, zero_rule) == []

    records_zero = [
        make_record("2026-09-01", error_rate=0.0),
        make_record("2026-09-02", error_rate=0.0),
        make_record("2026-09-03", error_rate=0.001),
    ]
    assert evaluate_error_budget_burn(records_zero, zero_rule) == [
        Alert(date(2026, 9, 3), "3", "/v1/payments", "error_budget_burn > 0 (2d)")
    ]

    one_rule = ErrorBudgetBurnRule(
        id="4",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=2,
        max_avg_error_rate=1.0,
    )
    records_one = [
        make_record("2026-09-01", error_rate=1.0),
        make_record("2026-09-02", error_rate=1.0),
    ]
    assert evaluate_error_budget_burn(records_one, one_rule) == []


def test_error_budget_burn_window_size_one_and_empty_records() -> None:
    rule = ErrorBudgetBurnRule(
        id="3",
        endpoint="/v1/payments",
        type="error_budget_burn",
        window_days=1,
        max_avg_error_rate=0.015,
    )
    assert evaluate_error_budget_burn([], rule) == []

    records = [
        make_record("2026-09-01", error_rate=0.015),
        make_record("2026-09-02", error_rate=0.016),
    ]
    alerts = evaluate_error_budget_burn(records, rule)
    assert alerts == [
        Alert(date(2026, 9, 2), "3", "/v1/payments", "error_budget_burn > 0.015 (1d)")
    ]
