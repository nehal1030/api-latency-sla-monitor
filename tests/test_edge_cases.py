"""Integration and edge-case tests executed through the CLI entry point."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from main import main

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_cli_sample_files_produce_expected_output() -> None:
    result = subprocess.run(
        [sys.executable, "main.py", "telemetry.csv", "rules.json"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "2026-09-03  1  /v1/payments  sla_breach > 300ms (2d)",
        "2026-09-06  2  /v1/orders    pct_spike > 25% (5d)",
        "2026-09-07  3  /v1/payments  error_budget_burn > 0.015 (7d)",
        "2026-09-09  4  /v1/orders    p95_volatility > 120ms (4d)",
    ]


def test_cli_sorted_vs_unsorted_telemetry_produces_identical_output(
    tmp_path: Path,
) -> None:
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "endpoint": "/v1/pay",
                    "type": "sla_breach",
                    "max_ms": 200,
                    "consecutive_days": 2,
                    "cooldown_days": 2,
                },
                {
                    "id": "2",
                    "endpoint": "/v1/pay",
                    "type": "error_budget_burn",
                    "window_days": 3,
                    "max_avg_error_rate": 0.02,
                },
            ]
        ),
        encoding="utf-8",
    )

    rows = [
        "2026-08-31,/v1/pay,180,0.01",
        "2026-09-01,/v1/pay,210,0.01",
        "2026-09-02,/v1/pay,220,0.02",
        "2026-09-03,/v1/pay,150,0.04",
    ]
    sorted_csv = tmp_path / "sorted.csv"
    sorted_csv.write_text(
        "date,endpoint,p95_ms,error_rate\n" + "\n".join(rows) + "\n", encoding="utf-8"
    )
    unsorted_csv = tmp_path / "unsorted.csv"
    unsorted_csv.write_text(
        "date,endpoint,p95_ms,error_rate\n" + "\n".join(reversed(rows)) + "\n",
        encoding="utf-8",
    )

    res_sorted = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), str(sorted_csv), str(rules_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    res_unsorted = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), str(unsorted_csv), str(rules_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert res_sorted.returncode == 0
    assert res_unsorted.returncode == 0
    assert res_sorted.stdout == res_unsorted.stdout
    assert res_sorted.stdout.splitlines() == [
        "2026-09-02  1  /v1/pay  sla_breach > 200ms (2d)",
        "2026-09-03  2  /v1/pay  error_budget_burn > 0.02 (3d)",
    ]


def test_cli_no_alerts_prints_nothing_and_exits_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "ok.csv"
    csv_path.write_text(
        "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/pay,100,0.001\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "endpoint": "/v1/pay",
                    "type": "sla_breach",
                    "max_ms": 300,
                    "consecutive_days": 2,
                    "cooldown_days": 3,
                }
            ]
        ),
        encoding="utf-8",
    )

    exit_code = main([str(csv_path), str(rules_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == ""
    assert captured.err == ""


def test_cli_empty_rules_with_telemetry_outputs_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "telemetry.csv"
    csv_path.write_text(
        "date,endpoint,p95_ms,error_rate\n"
        "2026-09-01,/v1/pay,500,0.5\n"
        "2026-09-02,/v1/pay,500,0.5\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "empty.json"
    rules_path.write_text("[]", encoding="utf-8")

    exit_code = main([str(csv_path), str(rules_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == ""
    assert captured.err == ""


def test_cli_header_only_csv_with_rules_outputs_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    csv_path = tmp_path / "header_only.csv"
    csv_path.write_text("date,endpoint,p95_ms,error_rate\n", encoding="utf-8")
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "endpoint": "/v1/pay",
                    "type": "sla_breach",
                    "max_ms": 300,
                    "consecutive_days": 1,
                    "cooldown_days": 0,
                }
            ]
        ),
        encoding="utf-8",
    )

    exit_code = main([str(csv_path), str(rules_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == ""
    assert captured.err == ""


def test_cli_invalid_input_returns_nonzero_and_writes_to_stderr(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text("date,endpoint,p95_ms,error_rate\n2026-09-01,/a,-5,0.01\n", encoding="utf-8")
    rules_path = tmp_path / "rules.json"
    rules_path.write_text("[]", encoding="utf-8")

    exit_code = main([str(bad_csv), str(rules_path)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "Error:" in captured.err


def test_cli_missing_calendar_dates_in_rolling_windows_use_observation_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Missing 2026-09-02: sla_breach streak resets, while 3-observation rolling
    # windows still evaluate once 3 chronological observations exist.
    csv_path = tmp_path / "gaps.csv"
    csv_path.write_text(
        "date,endpoint,p95_ms,error_rate\n"
        "2026-08-30,/v1/api,300,0.01\n"
        "2026-09-01,/v1/api,350,0.01\n"
        "2026-09-03,/v1/api,350,0.02\n"
        "2026-09-04,/v1/api,100,0.05\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": "1",
                    "endpoint": "/v1/api",
                    "type": "sla_breach",
                    "max_ms": 300,
                    "consecutive_days": 2,
                    "cooldown_days": 3,
                },
                {
                    "id": "2",
                    "endpoint": "/v1/api",
                    "type": "error_budget_burn",
                    "window_days": 3,
                    "max_avg_error_rate": 0.02,
                },
                {
                    "id": "3",
                    "endpoint": "/v1/api",
                    "type": "p95_volatility",
                    "window_days": 3,
                    "max_range_ms": 200,
                },
            ]
        ),
        encoding="utf-8",
    )

    exit_code = main([str(csv_path), str(rules_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out.splitlines() == [
        "2026-09-04  2  /v1/api  error_budget_burn > 0.02 (3d)",
        "2026-09-04  3  /v1/api  p95_volatility > 200ms (3d)",
    ]


@pytest.mark.parametrize(
    "cli_args",
    [
        pytest.param([], id="zero_arguments"),
        pytest.param(["telemetry.csv"], id="one_argument"),
        pytest.param(["telemetry.csv", "rules.json", "extra"], id="too_many_arguments"),
    ],
)
def test_cli_subprocess_invalid_argument_count_exits_nonzero(
    cli_args: list[str],
) -> None:
    result = subprocess.run(
        [sys.executable, "main.py", *cli_args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert "usage:" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "scenario,expected_stderr_fragment",
    [
        pytest.param("missing_csv", "not found", id="missing_telemetry_file"),
        pytest.param("missing_json", "not found", id="missing_rules_file"),
        pytest.param("invalid_json", "Invalid JSON", id="invalid_json"),
        pytest.param("invalid_csv", "cannot be negative", id="invalid_csv"),
        pytest.param("empty_csv", "empty or missing header", id="empty_0_byte_csv"),
        pytest.param("invalid_utf8_csv", "Failed to read telemetry CSV", id="invalid_utf8_csv"),
        pytest.param("invalid_utf8_json", "Failed to read rules JSON", id="invalid_utf8_json"),
    ],
)
def test_cli_subprocess_error_inputs_produce_clean_stderr(
    tmp_path: Path, scenario: str, expected_stderr_fragment: str
) -> None:
    valid_csv = tmp_path / "valid.csv"
    valid_csv.write_text(
        "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/pay,100,0.01\n",
        encoding="utf-8",
    )
    valid_json = tmp_path / "valid.json"
    valid_json.write_text("[]", encoding="utf-8")

    csv_arg = valid_csv
    json_arg = valid_json

    if scenario == "missing_csv":
        csv_arg = tmp_path / "does_not_exist.csv"
    elif scenario == "missing_json":
        json_arg = tmp_path / "does_not_exist.json"
    elif scenario == "invalid_json":
        json_arg = tmp_path / "bad.json"
        json_arg.write_text("{not valid json", encoding="utf-8")
    elif scenario == "invalid_csv":
        csv_arg = tmp_path / "bad.csv"
        csv_arg.write_text(
            "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/pay,-10,0.01\n",
            encoding="utf-8",
        )
    elif scenario == "empty_csv":
        csv_arg = tmp_path / "empty.csv"
        csv_arg.write_text("", encoding="utf-8")
    elif scenario == "invalid_utf8_csv":
        csv_arg = tmp_path / "bad_utf8.csv"
        csv_arg.write_bytes(b"\xff\xfe\xfa\xfb")
    elif scenario == "invalid_utf8_json":
        json_arg = tmp_path / "bad_utf8.json"
        json_arg.write_bytes(b"\xff\xfe\xfa\xfb")

    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), str(csv_arg), str(json_arg)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.startswith("Error:")
    assert expected_stderr_fragment in result.stderr
    assert "Traceback" not in result.stderr


def test_cli_subprocess_zero_alerts_outputs_nothing(tmp_path: Path) -> None:
    csv_path = tmp_path / "ok.csv"
    csv_path.write_text(
        "date,endpoint,p95_ms,error_rate\n2026-09-01,/v1/pay,100,0.001\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": 1,
                    "endpoint": "/v1/pay",
                    "type": "sla_breach",
                    "max_ms": 300,
                    "consecutive_days": 2,
                    "cooldown_days": 3,
                }
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), str(csv_path), str(rules_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_cli_subprocess_small_decimal_large_integer_and_interleaved_ordering(
    tmp_path: Path,
) -> None:
    csv_path = tmp_path / "interleaved.csv"
    csv_path.write_text(
        "date,endpoint,p95_ms,error_rate,notes\n"
        "2026-09-02,/v1/alpha,150000,0.0000000001,day2\n"
        "2026-08-31,/v1/beta-long,100,0.0000000000,day0\n"
        "2026-09-01,/v1/beta-long,100,0.0000000000,day1\n"
        "2026-09-01,/v1/alpha,120000,0.0000000000,day1\n"
        "2026-09-02,/v1/beta-long,100,0.00000000003,day2\n",
        encoding="utf-8",
    )
    rules_path = tmp_path / "rules.json"
    rules_path.write_text(
        json.dumps(
            [
                {
                    "id": 10,
                    "endpoint": "/v1/alpha",
                    "type": "sla_breach",
                    "max_ms": 100000.0,
                    "consecutive_days": 2,
                    "cooldown_days": 3,
                },
                {
                    "id": "2",
                    "endpoint": "/v1/beta-long",
                    "type": "error_budget_burn",
                    "window_days": 2,
                    "max_avg_error_rate": 1e-11,
                },
            ]
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "main.py"), str(csv_path), str(rules_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "2026-09-02  2   /v1/beta-long  error_budget_burn > 0.00000000001 (2d)",
        "2026-09-02  10  /v1/alpha      sla_breach > 100000ms (2d)",
    ]
