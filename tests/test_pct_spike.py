"""Unit tests for the pct_spike rule."""

from __future__ import annotations

from datetime import date

from models import Alert, PctSpikeRule
from rules import evaluate_pct_spike
from tests.conftest import make_record


def test_pct_spike_fires_on_first_qualifying_day_excluding_today() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=5,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=240),
        make_record("2026-09-02", "/v1/orders", p95_ms=230),
        make_record("2026-09-03", "/v1/orders", p95_ms=245),
        make_record("2026-09-04", "/v1/orders", p95_ms=235),
        make_record("2026-09-05", "/v1/orders", p95_ms=250),
        # baseline = (240+230+245+235+250)/5 = 240; +25% => 300; today=315 -> fires!
        make_record("2026-09-06", "/v1/orders", p95_ms=315),
        # baseline = (230+245+235+250+315)/5 = 255; +25% => 318.75; today=325 -> still true, no repeat
        make_record("2026-09-07", "/v1/orders", p95_ms=325),
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 6),
            rule_id="2",
            endpoint="/v1/orders",
            message="pct_spike > 25% (5d)",
        )
    ]


def test_pct_spike_incomplete_window_never_fires() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=5,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=200),
        make_record("2026-09-04", "/v1/orders", p95_ms=200),
        make_record("2026-09-05", "/v1/orders", p95_ms=500),  # only 4 prior observations
    ]

    assert evaluate_pct_spike(records, rule) == []


def test_pct_spike_exact_threshold_and_ieee754_boundary() -> None:
    # Tests exact equality: baseline=200, increase_pct=29, today=258 -> exact 29%
    # In raw float, ((258-200)/200)*100 = 28.999999999999996 < 29!
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=3,
        increase_pct=29,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=200),
        make_record("2026-09-04", "/v1/orders", p95_ms=258),
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(
            date=date(2026, 9, 4),
            rule_id="2",
            endpoint="/v1/orders",
            message="pct_spike > 29% (3d)",
        )
    ]


def test_pct_spike_just_below_increase_pct_does_not_fire() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=249.99),  # +24.995% < 25%
    ]

    assert evaluate_pct_spike(records, rule) == []


def test_pct_spike_below_min_baseline_suppressed() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=3,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100),
        make_record("2026-09-02", "/v1/orders", p95_ms=100),
        make_record("2026-09-03", "/v1/orders", p95_ms=100),
        make_record("2026-09-04", "/v1/orders", p95_ms=300),  # +200% but baseline=100 < 200
    ]

    assert evaluate_pct_spike(records, rule) == []


def test_pct_spike_re_triggers_after_returning_to_normal() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=260),  # baseline=200, +30% -> fires
        make_record("2026-09-04", "/v1/orders", p95_ms=230),  # baseline=230, 0% -> resets
        make_record("2026-09-05", "/v1/orders", p95_ms=245),  # baseline=245, 0% -> false
        make_record("2026-09-06", "/v1/orders", p95_ms=320),  # baseline=237.5, +34.7% -> fires
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "2", "/v1/orders", "pct_spike > 25% (2d)"),
        Alert(date(2026, 9, 6), "2", "/v1/orders", "pct_spike > 25% (2d)"),
    ]


def test_pct_spike_multiple_consecutive_qualifying_days_fires_only_first() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=260),  # mean=200, +30% -> fires
        make_record("2026-09-04", "/v1/orders", p95_ms=300),  # mean=230, +30.43% -> suppressed
        make_record("2026-09-05", "/v1/orders", p95_ms=360),  # mean=280, +28.57% -> suppressed
        make_record("2026-09-06", "/v1/orders", p95_ms=420),  # mean=330, +27.27% -> suppressed
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 3), "2", "/v1/orders", "pct_spike > 25% (2d)")
    ]


def test_pct_spike_sliding_window_evicts_older_observations() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=1000),  # evicted by Sep 04
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=200),
        # Prior 2d mean = (200+200)/2 = 200 -> +25% fires! (All-prior mean would be 466.7)
        make_record("2026-09-04", "/v1/orders", p95_ms=250),
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 4), "2", "/v1/orders", "pct_spike > 25% (2d)")
    ]


def test_pct_spike_out_of_order_records() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=3,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-04", "/v1/orders", p95_ms=250),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-03", "/v1/orders", p95_ms=200),
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 4), "2", "/v1/orders", "pct_spike > 25% (3d)")
    ]


def test_pct_spike_missing_calendar_dates_uses_observation_window() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        # 2026-09-02 missing
        make_record("2026-09-04", "/v1/orders", p95_ms=200),
        # 2026-09-05 and 2026-09-06 missing
        make_record("2026-09-07", "/v1/orders", p95_ms=250),
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 7), "2", "/v1/orders", "pct_spike > 25% (2d)")
    ]


def test_pct_spike_min_baseline_zero_allows_low_positive_and_blocks_zero_mean() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=0,
    )
    zero_baseline_records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=0),
        make_record("2026-09-02", "/v1/orders", p95_ms=0),
        make_record("2026-09-03", "/v1/orders", p95_ms=100),  # baseline=0 -> cannot divide
    ]
    assert evaluate_pct_spike(zero_baseline_records, rule) == []

    low_baseline_records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=10),
        make_record("2026-09-02", "/v1/orders", p95_ms=10),
        make_record("2026-09-03", "/v1/orders", p95_ms=13),  # +30% >= 25%
    ]
    alerts = evaluate_pct_spike(low_baseline_records, rule)
    assert alerts == [
        Alert(date(2026, 9, 3), "2", "/v1/orders", "pct_spike > 25% (2d)")
    ]


def test_pct_spike_exact_min_baseline_boundary() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    just_below = [
        make_record("2026-09-01", "/v1/orders", p95_ms=199),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),  # mean = 199.5 < 200
        make_record("2026-09-03", "/v1/orders", p95_ms=400),
    ]
    assert evaluate_pct_spike(just_below, rule) == []

    exact_match = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=200),  # mean = 200 == 200
        make_record("2026-09-03", "/v1/orders", p95_ms=250),  # +25%
    ]
    alerts = evaluate_pct_spike(exact_match, rule)
    assert alerts == [
        Alert(date(2026, 9, 3), "2", "/v1/orders", "pct_spike > 25% (2d)")
    ]


def test_pct_spike_fractional_thresholds_and_values() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=12.5,
        min_baseline_ms=100.5,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100.4),
        make_record("2026-09-02", "/v1/orders", p95_ms=100.6),  # mean = 100.5
        make_record("2026-09-03", "/v1/orders", p95_ms=113.06),  # +12.4975% < 12.5%
        make_record("2026-09-04", "/v1/orders", p95_ms=100.4),
        make_record("2026-09-05", "/v1/orders", p95_ms=100.6),  # mean = 100.5
        make_record("2026-09-06", "/v1/orders", p95_ms=113.0625),  # exact +12.5% -> fires
    ]

    alerts = evaluate_pct_spike(records, rule)

    assert alerts == [
        Alert(date(2026, 9, 6), "2", "/v1/orders", "pct_spike > 12.5% (2d)")
    ]


def test_pct_spike_today_excluded_even_when_huge_value_would_inflate_baseline() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=2,
        increase_pct=25,
        min_baseline_ms=200,
    )
    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=100),
        make_record("2026-09-02", "/v1/orders", p95_ms=100),
        # Prior baseline is 100 (< 200). Including today (1000) would push mean > 200.
        make_record("2026-09-03", "/v1/orders", p95_ms=1000),
    ]
    assert evaluate_pct_spike(records, rule) == []


def test_pct_spike_window_size_one_and_empty_records() -> None:
    rule = PctSpikeRule(
        id="2",
        endpoint="/v1/orders",
        type="pct_spike",
        window_days=1,
        increase_pct=25,
        min_baseline_ms=200,
    )
    assert evaluate_pct_spike([], rule) == []

    records = [
        make_record("2026-09-01", "/v1/orders", p95_ms=200),
        make_record("2026-09-02", "/v1/orders", p95_ms=250),  # +25% over Sep 01
    ]
    alerts = evaluate_pct_spike(records, rule)
    assert alerts == [
        Alert(date(2026, 9, 2), "2", "/v1/orders", "pct_spike > 25% (1d)")
    ]
