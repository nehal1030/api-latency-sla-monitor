"""CSV telemetry and JSON rule parsing with strict schema and domain validation."""

from __future__ import annotations

import csv
from datetime import date, datetime
import json
import math
from pathlib import Path
import re
from typing import Any

from models import (
    ErrorBudgetBurnRule,
    P95VolatilityRule,
    PctSpikeRule,
    RuleConfig,
    SlaBreachRule,
    TelemetryRecord,
    ValidationError,
)

REQUIRED_CSV_COLUMNS = ("date", "endpoint", "p95_ms", "error_rate")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SUPPORTED_RULE_TYPES = frozenset(
    {"sla_breach", "pct_spike", "error_budget_burn", "p95_volatility"}
)


def _parse_strict_date(raw_value: str, row_num: int) -> date:
    """Parse an ISO YYYY-MM-DD date string strictly."""
    value = raw_value.strip()
    if not DATE_PATTERN.fullmatch(value):
        raise ValidationError(
            f"Row {row_num}: invalid date {raw_value!r}; expected YYYY-MM-DD."
        )
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValidationError(
            f"Row {row_num}: invalid calendar date {raw_value!r}: {exc}"
        ) from exc


def _parse_finite_float(raw_value: str, field_name: str, row_num: int) -> float:
    """Parse a finite floating-point number from a CSV cell."""
    value_str = raw_value.strip()
    if not value_str:
        raise ValidationError(
            f"Row {row_num}: missing value for '{field_name}'."
        )
    try:
        parsed = float(value_str)
    except ValueError as exc:
        raise ValidationError(
            f"Row {row_num}: invalid numeric value for '{field_name}': {raw_value!r}."
        ) from exc
    if not math.isfinite(parsed):
        raise ValidationError(
            f"Row {row_num}: '{field_name}' must be a finite number, got {raw_value!r}."
        )
    return parsed


def load_telemetry(csv_path: str | Path) -> list[TelemetryRecord]:
    """Load and validate API telemetry records from a CSV file.

    Raises:
        ValidationError: If the file cannot be read, headers are missing/invalid,
            any row has invalid types/values, or duplicate (endpoint, date) rows exist.
    """
    path = Path(csv_path)
    if not path.is_file():
        raise ValidationError(f"Telemetry CSV file not found: {path}")

    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            if reader.fieldnames is None:
                raise ValidationError(
                    f"Telemetry CSV file is empty or missing header row: {path}"
                )

            cleaned_headers = [header.strip() for header in reader.fieldnames]
            if len(set(cleaned_headers)) != len(cleaned_headers):
                raise ValidationError(
                    f"Telemetry CSV contains duplicate column headers: {reader.fieldnames}"
                )

            missing_cols = [
                col for col in REQUIRED_CSV_COLUMNS if col not in cleaned_headers
            ]
            if missing_cols:
                raise ValidationError(
                    f"Telemetry CSV missing required columns: {', '.join(missing_cols)}"
                )

            reader.fieldnames = cleaned_headers
            records: list[TelemetryRecord] = []
            seen_keys: set[tuple[str, date]] = set()

            for row_num, row in enumerate(reader, start=2):
                if None in row:
                    raise ValidationError(
                        f"Row {row_num}: unexpected extra columns in CSV row."
                    )
                for col in REQUIRED_CSV_COLUMNS:
                    if row.get(col) is None:
                        raise ValidationError(
                            f"Row {row_num}: missing value for column '{col}'."
                        )

                parsed_date = _parse_strict_date(row["date"], row_num)
                endpoint = row["endpoint"].strip()
                if not endpoint:
                    raise ValidationError(
                        f"Row {row_num}: 'endpoint' must be a non-empty string."
                    )
                if "\x00" in endpoint:
                    raise ValidationError(
                        f"Row {row_num}: 'endpoint' contains an invalid NUL byte."
                    )

                p95_ms = _parse_finite_float(row["p95_ms"], "p95_ms", row_num)
                if p95_ms < 0:
                    raise ValidationError(
                        f"Row {row_num}: 'p95_ms' cannot be negative, got {p95_ms}."
                    )

                error_rate = _parse_finite_float(
                    row["error_rate"], "error_rate", row_num
                )
                if not (0.0 <= error_rate <= 1.0):
                    raise ValidationError(
                        f"Row {row_num}: 'error_rate' must be between 0.0 and 1.0, "
                        f"got {error_rate}."
                    )

                dedup_key = (endpoint, parsed_date)
                if dedup_key in seen_keys:
                    raise ValidationError(
                        f"Row {row_num}: duplicate telemetry record for endpoint "
                        f"{endpoint!r} on date {parsed_date.isoformat()}."
                    )
                seen_keys.add(dedup_key)

                records.append(
                    TelemetryRecord(
                        date=parsed_date,
                        endpoint=endpoint,
                        p95_ms=p95_ms,
                        error_rate=error_rate,
                    )
                )
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ValidationError(f"Failed to read telemetry CSV '{path}': {exc}") from exc

    return records


def _parse_rule_id(rule: dict[str, Any], index: int) -> str:
    """Validate and normalize a rule ID from a non-empty string or integer."""
    if "id" not in rule:
        raise ValidationError(f"Rule at index {index}: missing required field 'id'.")
    value = rule["id"]
    if isinstance(value, bool):
        raise ValidationError(
            f"Rule at index {index}: 'id' cannot be a boolean."
        )
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValidationError(
                f"Rule at index {index}: 'id' must be a non-empty string."
            )
        return stripped
    raise ValidationError(
        f"Rule at index {index}: 'id' must be a non-empty string or integer, "
        f"got {type(value).__name__}."
    )


def _require_non_empty_str(rule: dict[str, Any], key: str, index: int) -> str:
    """Validate that a required key exists and is a non-empty string."""
    if key not in rule:
        raise ValidationError(f"Rule at index {index}: missing required field '{key}'.")
    value = rule[key]
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(
            f"Rule at index {index}: '{key}' must be a non-empty string."
        )
    return value.strip()


def _require_int(
    rule: dict[str, Any], key: str, index: int, *, min_value: int
) -> int:
    """Validate that a required key is an integer (excluding bool) >= min_value."""
    if key not in rule:
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): missing required field '{key}'."
        )
    value = rule[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be an integer."
        )
    if value < min_value:
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be >= {min_value}, "
            f"got {value}."
        )
    return value


def _require_number(
    rule: dict[str, Any],
    key: str,
    index: int,
    *,
    min_value: float | None = None,
    max_value: float | None = None,
    strict_min: bool = False,
) -> float:
    """Validate that a required key is a finite int/float (excluding bool) within bounds."""
    if key not in rule:
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): missing required field '{key}'."
        )
    value = rule[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be a number."
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be finite."
        )
    if min_value is not None:
        if strict_min and numeric <= min_value:
            raise ValidationError(
                f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be > "
                f"{min_value}, got {numeric}."
            )
        if not strict_min and numeric < min_value:
            raise ValidationError(
                f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be >= "
                f"{min_value}, got {numeric}."
            )
    if max_value is not None and numeric > max_value:
        raise ValidationError(
            f"Rule at index {index} (id={rule.get('id')!r}): '{key}' must be <= "
            f"{max_value}, got {numeric}."
        )
    return numeric


def _parse_rule(raw_rule: Any, index: int, seen_ids: set[str]) -> RuleConfig:
    """Parse and validate a single rule dictionary into a typed RuleConfig."""
    if not isinstance(raw_rule, dict):
        raise ValidationError(
            f"Rule at index {index}: expected a JSON object, got {type(raw_rule).__name__}."
        )

    rule_id = _parse_rule_id(raw_rule, index)
    if rule_id in seen_ids:
        raise ValidationError(
            f"Rule at index {index}: duplicate rule id {rule_id!r}."
        )
    seen_ids.add(rule_id)

    endpoint = _require_non_empty_str(raw_rule, "endpoint", index)
    rule_type = _require_non_empty_str(raw_rule, "type", index)

    if rule_type not in SUPPORTED_RULE_TYPES:
        raise ValidationError(
            f"Rule at index {index} (id={rule_id!r}): unknown rule type {rule_type!r}."
        )

    if rule_type == "sla_breach":
        return SlaBreachRule(
            id=rule_id,
            endpoint=endpoint,
            type=rule_type,
            max_ms=_require_number(raw_rule, "max_ms", index, min_value=0.0),
            consecutive_days=_require_int(
                raw_rule, "consecutive_days", index, min_value=1
            ),
            cooldown_days=_require_int(
                raw_rule, "cooldown_days", index, min_value=0
            ),
        )

    if rule_type == "pct_spike":
        return PctSpikeRule(
            id=rule_id,
            endpoint=endpoint,
            type=rule_type,
            window_days=_require_int(raw_rule, "window_days", index, min_value=1),
            increase_pct=_require_number(
                raw_rule, "increase_pct", index, min_value=0.0, strict_min=True
            ),
            min_baseline_ms=_require_number(
                raw_rule, "min_baseline_ms", index, min_value=0.0
            ),
        )

    if rule_type == "error_budget_burn":
        return ErrorBudgetBurnRule(
            id=rule_id,
            endpoint=endpoint,
            type=rule_type,
            window_days=_require_int(raw_rule, "window_days", index, min_value=1),
            max_avg_error_rate=_require_number(
                raw_rule,
                "max_avg_error_rate",
                index,
                min_value=0.0,
                max_value=1.0,
            ),
        )

    return P95VolatilityRule(
        id=rule_id,
        endpoint=endpoint,
        type=rule_type,
        window_days=_require_int(raw_rule, "window_days", index, min_value=1),
        max_range_ms=_require_number(raw_rule, "max_range_ms", index, min_value=0.0),
    )


def load_rules(json_path: str | Path) -> list[RuleConfig]:
    """Load and validate alert rules from a JSON file.

    Raises:
        ValidationError: If the file cannot be read, JSON is malformed,
            top-level value is not a list, or any rule fails validation.
    """
    path = Path(json_path)
    if not path.is_file():
        raise ValidationError(f"Rules JSON file not found: {path}")

    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            raw_data = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"Invalid JSON in rules file '{path}': {exc}") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ValidationError(f"Failed to read rules JSON '{path}': {exc}") from exc

    if not isinstance(raw_data, list):
        raise ValidationError(
            f"Rules JSON must contain a top-level array, got {type(raw_data).__name__}."
        )

    seen_ids: set[str] = set()
    return [_parse_rule(item, idx, seen_ids) for idx, item in enumerate(raw_data)]
