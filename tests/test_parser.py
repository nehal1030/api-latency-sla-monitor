"""Unit tests for CSV and JSON parsing and validation."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path

import pytest

from models import (
    ErrorBudgetBurnRule,
    P95VolatilityRule,
    PctSpikeRule,
    SlaBreachRule,
    TelemetryRecord,
    ValidationError,
)
from parser import load_rules, load_telemetry


def test_load_valid_telemetry_handles_unsorted_dates_and_bom(tmp_path: Path) -> None:
    csv_file = tmp_path / "telemetry.csv"
    csv_file.write_text(
        "\ufeffdate,endpoint,p95_ms,error_rate\n"
        "2026-09-03,/v1/payments,325.5,0.008\n"
        "2026-09-01,/v1/orders,240,0.0\n"
        "2026-09-02,/v1/payments,0,1.0\n",
        encoding="utf-8",
    )

    records = load_telemetry(csv_file)

    assert records == [
        TelemetryRecord(
            date=date(2026, 9, 3),
            endpoint="/v1/payments",
            p95_ms=325.5,
            error_rate=0.008,
        ),
        TelemetryRecord(
            date=date(2026, 9, 1),
            endpoint="/v1/orders",
            p95_ms=240.0,
            error_rate=0.0,
        ),
        TelemetryRecord(
            date=date(2026, 9, 2),
            endpoint="/v1/payments",
            p95_ms=0.0,
            error_rate=1.0,
        ),
    ]


def test_load_telemetry_allows_same_date_for_different_endpoints(tmp_path: Path) -> None:
    csv_file = tmp_path / "same_date_diff_endpoints.csv"
    csv_file.write_text(
        "date,endpoint,p95_ms,error_rate\n"
        "2026-09-01,/v1/payments,180,0.004\n"
        "2026-09-01,/v1/orders,240,0.012\n",
        encoding="utf-8",
    )

    records = load_telemetry(csv_file)

    assert records == [
        TelemetryRecord(
            date=date(2026, 9, 1),
            endpoint="/v1/payments",
            p95_ms=180.0,
            error_rate=0.004,
        ),
        TelemetryRecord(
            date=date(2026, 9, 1),
            endpoint="/v1/orders",
            p95_ms=240.0,
            error_rate=0.012,
        ),
    ]


def test_load_header_only_csv_returns_empty_list(tmp_path: Path) -> None:
    csv_file = tmp_path / "empty_rows.csv"
    csv_file.write_text("date,endpoint,p95_ms,error_rate\n", encoding="utf-8")

    assert load_telemetry(csv_file) == []


@pytest.mark.parametrize(
    "content,expected_msg",
    [
        ("", "empty or missing header"),
        ("date,endpoint,p95_ms\n2026-09-01,/v1/a,100\n", "missing required columns"),
        ("date,date,endpoint,p95_ms,error_rate\n", "duplicate column headers"),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100\n",
            "missing value for column",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,0.01,extra\n",
            "unexpected extra columns",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n20260901,/v1/a,100,0.01\n",
            "invalid date",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-02-30,/v1/a,100,0.01\n",
            "invalid calendar date",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,   ,100,0.01\n",
            "non-empty string",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,-1,0.01\n",
            "cannot be negative",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,nan,0.01\n",
            "finite number",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,inf,0.01\n",
            "finite number",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,-inf,0.01\n",
            "finite number",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,inf\n",
            "finite number",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,-inf\n",
            "finite number",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n,/v1/a,100,0.01\n",
            "invalid date",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,,0.01\n",
            "missing value for 'p95_ms'",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,\n",
            "missing value for 'error_rate'",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,abc,0.01\n",
            "invalid numeric value",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,-0.01\n",
            "between 0.0 and 1.0",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,1.05\n",
            "between 0.0 and 1.0",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/a,100,5%\n",
            "invalid numeric value",
        ),
        (
            "date,endpoint,p95_ms,error_rate\n"
            "2026-09-01,/v1/a,100,0.01\n"
            "2026-09-01,/v1/a,120,0.02\n",
            "duplicate telemetry record",
        ),
    ],
)
def test_load_telemetry_invalid_inputs_raise_validation_error(
    tmp_path: Path, content: str, expected_msg: str
) -> None:
    csv_file = tmp_path / "bad.csv"
    csv_file.write_text(content, encoding="utf-8")

    with pytest.raises(ValidationError, match=expected_msg):
        load_telemetry(csv_file)


def test_load_telemetry_missing_file_raises_validation_error(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="not found"):
        load_telemetry(tmp_path / "missing.csv")


def test_load_valid_rules_all_four_types(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.json"
    rules_file.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "endpoint": "/v1/payments",
                    "type": "sla_breach",
                    "max_ms": 300,
                    "consecutive_days": 2,
                    "cooldown_days": 3,
                },
                {
                    "id": "2",
                    "endpoint": "/v1/orders",
                    "type": "pct_spike",
                    "window_days": 5,
                    "increase_pct": 25,
                    "min_baseline_ms": 200,
                },
                {
                    "id": "3",
                    "endpoint": "/v1/payments",
                    "type": "error_budget_burn",
                    "window_days": 7,
                    "max_avg_error_rate": 0.015,
                },
                {
                    "id": "4",
                    "endpoint": "/v1/orders",
                    "type": "p95_volatility",
                    "window_days": 4,
                    "max_range_ms": 120,
                },
            ]
        ),
        encoding="utf-8",
    )

    rules = load_rules(rules_file)

    assert len(rules) == 4
    assert isinstance(rules[0], SlaBreachRule)
    assert isinstance(rules[1], PctSpikeRule)
    assert isinstance(rules[2], ErrorBudgetBurnRule)
    assert isinstance(rules[3], P95VolatilityRule)
    assert rules == [
        SlaBreachRule(
            id="1",
            endpoint="/v1/payments",
            type="sla_breach",
            max_ms=300.0,
            consecutive_days=2,
            cooldown_days=3,
        ),
        PctSpikeRule(
            id="2",
            endpoint="/v1/orders",
            type="pct_spike",
            window_days=5,
            increase_pct=25.0,
            min_baseline_ms=200.0,
        ),
        ErrorBudgetBurnRule(
            id="3",
            endpoint="/v1/payments",
            type="error_budget_burn",
            window_days=7,
            max_avg_error_rate=0.015,
        ),
        P95VolatilityRule(
            id="4",
            endpoint="/v1/orders",
            type="p95_volatility",
            window_days=4,
            max_range_ms=120.0,
        ),
    ]


def test_load_empty_rules_array_returns_empty_list(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.json"
    rules_file.write_text("[]", encoding="utf-8")

    assert load_rules(rules_file) == []


@pytest.mark.parametrize(
    "raw_text,expected_msg",
    [
        ("{bad json", "Invalid JSON"),
        ("{}", "top-level array"),
        ('["not-an-object"]', "expected a JSON object"),
        ('[{"endpoint": "/a", "type": "sla_breach"}]', "missing required field 'id'"),
        (
            '[{"id": "1", "endpoint": "/a", "type": "unknown_rule"}]',
            "unknown rule type",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1},'
            '{"id": "1", "endpoint": "/b", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "duplicate rule id",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": -1, "consecutive_days": 2, "cooldown_days": 1}]',
            "must be >= 0.0",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": true, "cooldown_days": 1}]',
            "must be an integer",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 0, "cooldown_days": 1}]',
            "must be >= 1",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": -1}]',
            "must be >= 0",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 0, "increase_pct": 25, "min_baseline_ms": 200}]',
            "must be >= 1",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 5, "increase_pct": 0, "min_baseline_ms": 200}]',
            "must be > 0.0",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 5, "increase_pct": -5, "min_baseline_ms": 200}]',
            "must be > 0.0",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 5, "increase_pct": 25, "min_baseline_ms": -0.1}]',
            "must be >= 0.0",
        ),
        (
            '[{"id": "1", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "missing required field 'endpoint'",
        ),
        (
            '[{"id": "1", "endpoint": "   ", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "'endpoint' must be a non-empty string",
        ),
        (
            '[{"id": "1", "endpoint": 123, "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "'endpoint' must be a non-empty string",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "missing required field 'type'",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "  ", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "'type' must be a non-empty string",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": 99, "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "'type' must be a non-empty string",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "consecutive_days": 2, "cooldown_days": 1}]',
            "missing required field 'max_ms'",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "cooldown_days": 1}]',
            "missing required field 'consecutive_days'",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2}]',
            "missing required field 'cooldown_days'",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "increase_pct": 25, "min_baseline_ms": 200}]',
            "missing required field 'window_days'",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 5, "min_baseline_ms": 200}]',
            "missing required field 'increase_pct'",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 5, "increase_pct": 25}]',
            "missing required field 'min_baseline_ms'",
        ),
        (
            '[{"id": "3", "endpoint": "/a", "type": "error_budget_burn", "max_avg_error_rate": 0.015}]',
            "missing required field 'window_days'",
        ),
        (
            '[{"id": "3", "endpoint": "/a", "type": "error_budget_burn", "window_days": 7}]',
            "missing required field 'max_avg_error_rate'",
        ),
        (
            '[{"id": "4", "endpoint": "/a", "type": "p95_volatility", "max_range_ms": 120}]',
            "missing required field 'window_days'",
        ),
        (
            '[{"id": "4", "endpoint": "/a", "type": "p95_volatility", "window_days": 4}]',
            "missing required field 'max_range_ms'",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2.0, "cooldown_days": 1}]',
            "must be an integer",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2.5, "cooldown_days": 1}]',
            "must be an integer",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 2.0}]',
            "must be an integer",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 2.5}]',
            "must be an integer",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 2.0, "increase_pct": 25, "min_baseline_ms": 200}]',
            "must be an integer",
        ),
        (
            '[{"id": "2", "endpoint": "/a", "type": "pct_spike", "window_days": 2.5, "increase_pct": 25, "min_baseline_ms": 200}]',
            "must be an integer",
        ),
        (
            '[{"id": "3", "endpoint": "/a", "type": "error_budget_burn", "window_days": 2.0, "max_avg_error_rate": 0.015}]',
            "must be an integer",
        ),
        (
            '[{"id": "3", "endpoint": "/a", "type": "error_budget_burn", "window_days": 2.5, "max_avg_error_rate": 0.015}]',
            "must be an integer",
        ),
        (
            '[{"id": "4", "endpoint": "/a", "type": "p95_volatility", "window_days": 2.0, "max_range_ms": 120}]',
            "must be an integer",
        ),
        (
            '[{"id": "4", "endpoint": "/a", "type": "p95_volatility", "window_days": 2.5, "max_range_ms": 120}]',
            "must be an integer",
        ),
        (
            '[{"id": true, "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "cannot be a boolean",
        ),
        (
            '[{"id": "   ", "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "non-empty string",
        ),
        (
            '[{"id": 1.5, "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "non-empty string or integer",
        ),
        (
            '[{"id": 1, "endpoint": "/a", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1},'
            '{"id": "1", "endpoint": "/b", "type": "sla_breach", "max_ms": 300, "consecutive_days": 2, "cooldown_days": 1}]',
            "duplicate rule id",
        ),
        (
            '[{"id": "1", "endpoint": "/a", "type": "sla_breach", "max_ms": NaN, "consecutive_days": 2, "cooldown_days": 1}]',
            "must be finite",
        ),
        (
            '[{"id": "3", "endpoint": "/a", "type": "error_budget_burn", "window_days": 7, "max_avg_error_rate": -0.01}]',
            "must be >= 0.0",
        ),
        (
            '[{"id": "3", "endpoint": "/a", "type": "error_budget_burn", "window_days": 7, "max_avg_error_rate": 1.2}]',
            "must be <= 1.0",
        ),
        (
            '[{"id": "4", "endpoint": "/a", "type": "p95_volatility", "window_days": 4, "max_range_ms": -10}]',
            "must be >= 0.0",
        ),
    ],
)
def test_load_rules_invalid_configs_raise_validation_error(
    tmp_path: Path, raw_text: str, expected_msg: str
) -> None:
    rules_file = tmp_path / "bad_rules.json"
    rules_file.write_text(raw_text, encoding="utf-8")

    with pytest.raises(ValidationError, match=expected_msg):
        load_rules(rules_file)


def test_load_rules_missing_file_raises_validation_error(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="not found"):
        load_rules(tmp_path / "missing.json")


def test_load_rules_accepts_integer_ids_and_min_baseline_zero(tmp_path: Path) -> None:
    rules_file = tmp_path / "rules.json"
    rules_file.write_text(
        json.dumps(
            [
                {
                    "id": 0,
                    "endpoint": "/v1/orders",
                    "type": "pct_spike",
                    "window_days": 3,
                    "increase_pct": 25,
                    "min_baseline_ms": 0,
                },
                {
                    "id": 42,
                    "endpoint": "/v1/payments",
                    "type": "sla_breach",
                    "max_ms": 300,
                    "consecutive_days": 2,
                    "cooldown_days": 3,
                },
            ]
        ),
        encoding="utf-8",
    )

    rules = load_rules(rules_file)

    assert rules[0].id == "0"
    assert isinstance(rules[0], PctSpikeRule)
    assert rules[0].min_baseline_ms == 0.0
    assert rules[1].id == "42"


def test_load_telemetry_allows_extra_columns(tmp_path: Path) -> None:
    csv_file = tmp_path / "extra_cols.csv"
    csv_file.write_text(
        "date,endpoint,p95_ms,error_rate,region\n"
        "2026-09-01,/v1/payments,180,0.004,us-east\n",
        encoding="utf-8",
    )

    records = load_telemetry(csv_file)

    assert len(records) == 1
    assert records[0].endpoint == "/v1/payments"


@pytest.mark.parametrize(
    "raw_bytes,expected_msg",
    [
        pytest.param(b"\xff\xfe\xfa\xfb", "Failed to read telemetry CSV", id="invalid_utf8"),
        pytest.param(
            b"date,endpoint,p95_ms,error_rate\n2026-09-01,/a\x00,100,0.01\n",
            "NUL byte",
            id="nul_in_endpoint",
        ),
        pytest.param(
            b"date,endpoint,p95_ms,error_rate\n2026-09-01,/a,100,0.01\x00\n",
            "invalid numeric value",
            id="nul_in_numeric_field",
        ),
        pytest.param(
            b'date,endpoint,p95_ms,error_rate\n2026-09-01,"/a"bad,100,0.01\n',
            "Failed to read telemetry CSV",
            id="malformed_csv_quoting",
        ),
    ],
)
def test_load_telemetry_invalid_utf8_and_malformed_csv_raise_validation_error(
    tmp_path: Path, raw_bytes: bytes, expected_msg: str
) -> None:
    bad_file = tmp_path / "bad_input.csv"
    bad_file.write_bytes(raw_bytes)
    with pytest.raises(ValidationError, match=expected_msg):
        load_telemetry(bad_file)


def test_load_rules_invalid_utf8_raises_validation_error(tmp_path: Path) -> None:
    bad_utf8 = tmp_path / "bad_utf8.json"
    bad_utf8.write_bytes(b"\xff\xfe\xfa\xfb")
    with pytest.raises(ValidationError, match="Failed to read rules JSON"):
        load_rules(bad_utf8)
