# Interview Preparation & Assessment Presentation Guide

## 1. Simple Explanation of the Project

The **API Latency SLA Monitor** is a Python command-line tool that reads daily API performance metrics (`p95_ms` latency and `error_rate`) from a CSV file and a list of alert rules from a JSON file. It groups the data by API endpoint, sorts each endpoint's records by date (even if the CSV rows are out of order), checks four alert rules, removes duplicate noise using incident/rising-edge and cooldown logic, and prints only the alerts that actually fired in date-and-rule order. If no rules fire, it prints nothing.

---

## 2. System Architecture and Execution Flow

The application follows a clean, modular pipeline where each file has one responsibility:

```text
telemetry.csv + rules.json
        │
        ▼
   [main.py]  ── Parses CLI args via argparse; handles ValidationError cleanly (stderr + exit 1)
        │
        ▼
  [parser.py] ── Loads & validates CSV rows and JSON rules into immutable dataclasses (models.py)
        │
        ▼
 [monitor.py] ── Groups records by endpoint, sorts chronologically, runs every rule independently
        │
        ▼
  [rules.py]  ── Evaluates sla_breach, pct_spike, error_budget_burn, and p95_volatility
        │
        ▼
  [output.py] ── Sorts alerts by (date, rule_id), aligns columns, prints to stdout (or nothing)
```

---

## 3. Explanation of All Four Algorithms with Formulas

All numeric threshold comparisons use Python's `decimal.Decimal` so IEEE-754 floating-point rounding never causes false positives or false negatives on exact boundaries.

### Rule 1: `sla_breach` (Consecutive Calendar-Day Breaches + Cooldown)
- **Condition each day:**
  $$\text{p95\_ms} > \text{max\_ms}$$
- **Streak & cooldown rules:**
  - If there is a missing calendar date between consecutive records (`(current_date - prev_date).days != 1`) or if `p95_ms <= max_ms`, reset `streak = 0`.
  - If `p95_ms > max_ms`, increment `streak += 1`.
  - `last_alert_date` is preserved across recovery days and calendar gaps so cooldown remains enforced.
- **Alert fires when BOTH hold:**
  1. `streak >= consecutive_days`
  2. `last_alert_date is None or (current_date - last_alert_date).days >= cooldown_days` (inclusive boundary)

### Rule 2: `pct_spike` (Exclusive Historical Baseline + Rising Edge)
- **Baseline window:** Previous `window_days` observations **excluding today** (`ordered[idx - window_days : idx]`). Requires `idx >= window_days`.
- **Formulas:**
  $$\text{baseline\_mean} = \frac{1}{\text{window\_days}} \sum_{k = idx - \text{window\_days}}^{idx - 1} \text{p95\_ms}_k$$
  $$\text{percentage\_increase} = \left(\frac{\text{today\_p95} - \text{baseline\_mean}}{\text{baseline\_mean}}\right) \times 100$$
- **Alert condition:**
  $$\text{baseline\_mean} > 0 \quad \text{and} \quad \text{baseline\_mean} \ge \text{min\_baseline\_ms} \quad \text{and} \quad \text{percentage\_increase} \ge \text{increase\_pct}$$
  *(Implemented algebraically without division as `(today_p95 * window_days - baseline_sum) * 100 >= increase_pct * baseline_sum`.)*
- **Noise suppression:** Fires only on a `False -> True` transition (`condition and not prev_active`).

### Rule 3: `error_budget_burn` (Inclusive Trailing Mean + Crossing Detection)
- **Trailing window:** Last `window_days` observations **including today** (`ordered[idx - window_days + 1 : idx + 1]`). Requires `idx >= window_days - 1`.
- **Formula:**
  $$\text{avg\_error\_rate} = \frac{1}{\text{window\_days}} \sum_{k = idx - \text{window\_days} + 1}^{idx} \text{error\_rate}_k$$
- **Alert condition:**
  $$\text{avg\_error\_rate} > \text{max\_avg\_error\_rate}$$
  *(Evaluated without division as `error_sum > max_avg_error_rate * window_days`.)*
- **Noise suppression:** Fires only when a previously observed complete window was at or below `max_avg_error_rate` and the current complete window crosses strictly above (`prev_above is False and is_above`, with `prev_above` initialized to `None`).

### Rule 4: `p95_volatility` (Inclusive Trailing Range + First-Day Detection)
- **Trailing window:** Last `window_days` observations **including today** (`ordered[idx - window_days + 1 : idx + 1]`). Requires `idx >= window_days - 1`.
- **Formula:**
  $$\text{range} = \max(\text{p95\_ms}) - \min(\text{p95\_ms})$$
- **Alert condition:**
  $$\text{range} > \text{max\_range\_ms}$$
- **Noise suppression:** Fires only when a previously observed complete window was at or below `max_avg_error_rate` and the current complete window crosses strictly above (`prev_above is False and is_above`, with `prev_above` initialized to `None`).

---

## 4. Important Functions in Each Python File

- **[models.py](file:///c:/Users/Acer/Desktop/api-latency-sla-monitor/models.py)**:
  - `ValidationError`: Custom exception raised for invalid CSV/JSON syntax, schema, or domain values.
  - `TelemetryRecord`, `Alert`, `SlaBreachRule`, `PctSpikeRule`, `ErrorBudgetBurnRule`, `P95VolatilityRule`: `@dataclass(frozen=True)` immutable data structures (`RuleConfig` union).
- **[parser.py](file:///c:/Users/Acer/Desktop/api-latency-sla-monitor/parser.py)**:
  - `load_telemetry(csv_path)`: Reads CSV with `utf-8-sig` and `strict=True`, checks required headers, validates strict `YYYY-MM-DD` dates (`_parse_strict_date`), finite numbers (`_parse_finite_float`), NUL bytes, and duplicate `(endpoint, date)` pairs.
  - `load_rules(json_path)` & `_parse_rule()`: Validates JSON array structure, normalizes rule IDs (`_parse_rule_id`), validates integer vs. boolean types (`_require_int`), and validates finite bounded numbers (`_require_number`).
- **[rules.py](file:///c:/Users/Acer/Desktop/api-latency-sla-monitor/rules.py)**:
  - `format_number(value)`: Formats thresholds cleanly without `.0` or scientific notation (even down to `1e-11`).
  - `evaluate_sla_breach`, `evaluate_pct_spike`, `evaluate_error_budget_burn`, `evaluate_p95_volatility`: Independent, stateless rule functions.
  - `evaluate_rule(records, rule)`: Dispatches to the matching rule evaluator.
- **[monitor.py](file:///c:/Users/Acer/Desktop/api-latency-sla-monitor/monitor.py)**:
  - `group_telemetry_by_endpoint(records)`: Buckets telemetry by endpoint and sorts each endpoint chronologically.
  - `evaluate_all_rules(records, rules)`: Evaluates every rule against its endpoint's sorted records and collects all triggered `Alert` objects.
- **[output.py](file:///c:/Users/Acer/Desktop/api-latency-sla-monitor/output.py)**:
  - `_rule_id_sort_key(rule_id)` & `sort_alerts(alerts)`: Sorts by `date` ascending, then `rule_id` (numeric IDs numerically, then non-numeric lexicographically).
  - `format_alerts(alerts)` & `print_alerts(alerts)`: Dynamically pads `rule_id` and `endpoint` columns and prints nothing when empty.
- **[main.py](file:///c:/Users/Acer/Desktop/api-latency-sla-monitor/main.py)**:
  - `build_argument_parser()` & `main(argv)`: Parses `telemetry_csv` and `rules_json`, catches `ValidationError` to write clean `Error: ...` messages to `stderr` with exit code `1`, and returns `0` on success.

---

## 5. Important Design Decisions and Edge Cases

1. **Cooldown-based `sla_breach` alerting:** Prevents alert spam inside the cooldown window using `(current_date - last_alert_date).days >= cooldown_days` (inclusive), while allowing a continuing breach to re-alert once `cooldown_days` have elapsed; resets `streak` only on a non-breach day or calendar gap while preserving `last_alert_date`.
2. **Missing calendar dates:** `sla_breach` requires consecutive *calendar* days (`diff == 1 day`), resetting `streak` on gaps while preserving `last_alert_date`; rolling rules (`pct_spike`, `error_budget_burn`, `p95_volatility`) use the trailing `window_days` chronological observations present and never fire on incomplete windows.
3. **Strict input validation:** Rejects out-of-range `error_rate` (`< 0` or `> 1`), negative latency, `NaN`/`Infinity`, duplicate `(endpoint, date)` rows, non-UTF-8 files, NUL bytes, malformed CSV quoting, boolean rule parameters (since `isinstance(True, int)` is `True` in Python), and duplicate rule IDs.
4. **Rule ID flexibility:** Accepts non-empty strings and non-boolean integers (normalized to strings internally).
5. **Exact decimal math:** Uses `Decimal` cross-multiplication so boundary cases like `((258 - 200) / 200) * 100 == 29%` or `(0.01 + 0.01 + 0.025) / 3 == 0.015` are never corrupted by binary floating-point rounding.

---

## 6. Why Python and the Standard Library Were Selected

- **Zero runtime deployment friction:** Using `argparse`, `csv`, `json`, `datetime`, and `decimal` means `python main.py telemetry.csv rules.json` runs anywhere with Python 3.10+—no virtual-environment dependency conflicts or heavy third-party packages like `pandas`.
- **Correctness tools built in:** `decimal.Decimal`, `datetime.date`, and `dataclasses` provide exact precision, calendar arithmetic, and clean immutability out of the box.
- **`pytest` for testing:** Concise assertions, `tmp_path` for isolated file tests, `@pytest.mark.parametrize` for validation matrices, and `capsys` for CLI stdout/stderr verification.

---

## 7. How the Tests Work

The test suite in `tests/` contains **164 automated tests** across 7 files:
- **Unit tests per rule** (`test_sla_breach.py`, `test_pct_spike.py`, `test_error_budget_burn.py`, `test_p95_volatility.py`): Test normal triggers, exact `>` vs. `>=` boundaries, IEEE-754 precision edges, incomplete windows, rising-edge suppression, recovery/re-triggering, out-of-order inputs, `window_days=1`, zero thresholds, and empty record lists.
- **Parser tests** (`test_parser.py`): Parameterized tests covering valid CSV/JSON, BOM, extra CSV columns, integer rule IDs, malformed CSV/JSON, invalid UTF-8, NUL bytes, duplicate keys, and bad rule schemas.
- **Monitor & output tests** (`test_monitor.py`): Endpoint isolation, multi-rule evaluation, `(date, rule_id)` sorting, column alignment, empty output, and `format_number(1e-11)`.
- **CLI integration tests** (`test_edge_cases.py`): Execute `main.py` via `subprocess.run` and `main([...])` to assert exact `stdout`, `stderr`, and exit codes (`0`, `1`, `2`).

---

## 8. Potential Technical Interviewer Questions with Clear Answers

1. **Q: How do you handle telemetry rows that arrive out of chronological order?**
   *A:* `group_telemetry_by_endpoint` in `monitor.py` groups records by endpoint and sorts each list by `date` ascending. Each rule evaluator also defensively sorts its input by `date`, so unit tests and CLI runs always process records chronologically.

2. **Q: Why did you separate `models.py` from `parser.py` and `rules.py`?**
   *A:* Putting immutable dataclasses and `ValidationError` in `models.py` avoids circular imports and keeps data contracts cleanly separated from I/O validation (`parser.py`) and business logic (`rules.py`).

3. **Q: What happens if `p95_ms` equals `max_ms` in `sla_breach`, or `range` equals `max_range_ms` in `p95_volatility`?**
   *A:* Neither triggers because both rules specify *strictly greater than* (`>`). Equal values reset the breach streak in `sla_breach` and reset `prev_active` in `p95_volatility`. In contrast, `pct_spike` uses `>=` for both `min_baseline_ms` and `increase_pct` as specified.

4. **Q: How do you prevent a continuous SLA breach or multi-day spike from spamming alerts every day?**
   *A:* For `sla_breach`, `last_alert_date` enforces `(current_date - last_alert_date).days >= cooldown_days`, suppressing alerts during cooldown while allowing a continuing breach to re-alert once `cooldown_days` have elapsed. For `pct_spike` and `p95_volatility`, a `prev_active` boolean implements rising-edge detection (`condition and not prev_active`), firing only on the `False -> True` transition; for `error_budget_burn`, `prev_above: bool | None = None` requires an observed `False -> True` crossing (`prev_above is False and is_above`).

5. **Q: How did you avoid floating-point rounding bugs on threshold boundaries?**
   *A:* Instead of dividing floats (where `((258 - 200)/200)*100` becomes `28.999999999999996`), we convert values via `Decimal(str(...))` and compare cross-multiplied sums (e.g., `error_sum > max_avg_error_rate * window_days`).

6. **Q: Why does `parser.py` check `isinstance(value, bool)` before `isinstance(value, int)`?**
   *A:* In Python, `bool` inherits from `int`, so `isinstance(True, int)` returns `True`. Checking `not isinstance(value, bool)` prevents JSON booleans like `true` from sneaking in as `1`.

7. **Q: How does your tool behave when zero alerts fire vs. when input is invalid?**
   *A:* When zero alerts fire (or rules `[]` / header-only CSV), `print_alerts` outputs nothing to `stdout` and `main.py` exits with `0`. When input is invalid, `ValidationError` is caught in `main.py`, a single `Error: ...` message is written to `stderr` (no raw traceback), and the process exits with `1`.

---

## 9. Demonstration Script (Terminal Commands)

Run these commands from the project root (`api-latency-sla-monitor/`):

```bash
# 1. Run the CLI with the sample telemetry and rules
python main.py telemetry.csv rules.json

# 2. Run the full automated test suite
pytest -v

# 3. Demonstrate clean error handling on invalid/missing input (writes to stderr, exit code 1)
python main.py nonexistent.csv rules.json
```

---

## 10. Six-Minute Presentation Script

- **0:00 – 0:45 | Introduction & Problem:**
  "Hello, I built the API Latency SLA Monitor, a pure-Python CLI tool designed to detect API latency and error-rate regressions from daily CSV telemetry and JSON rule definitions without alert fatigue. It runs with a single command—`python main.py telemetry.csv rules.json`—requires zero external runtime dependencies, and outputs only triggered alerts sorted by date and rule ID."

- **0:45 – 1:45 | Architecture & Validation:**
  "I structured the project into focused modules: `models.py` defines immutable frozen dataclasses so there is no shared mutable state; `parser.py` enforces strict schema and domain validation—checking ISO `YYYY-MM-DD` dates, rejecting negative latency, out-of-range error rates, duplicate endpoint/date rows, boolean-as-int JSON values, and malformed UTF-8 or CSV quoting; `monitor.py` isolates endpoints and sorts unsorted dates chronologically; `rules.py` runs the four algorithms independently; `output.py` handles deterministic sorting and aligned formatting; and `main.py` ties everything together with clean exit codes."

- **1:45 – 3:45 | The Four Detection Algorithms:**
  "Each rule captures a distinct operational failure mode:
  1. `sla_breach` triggers when latency is strictly greater than `max_ms` for `consecutive_days` consecutive calendar days and at least `cooldown_days` have elapsed since the previous alert, preserving `last_alert_date` across recovery or missing dates.
  2. `pct_spike` computes the baseline mean from the prior `window_days` observations excluding today, verifies the baseline meets `min_baseline_ms`, and triggers on the first day the percentage increase is `>= increase_pct`.
  3. `error_budget_burn` checks the trailing `window_days` mean error rate including today and fires on the first day it crosses from an observed at-or-below complete window to strictly above `max_avg_error_rate`.
  4. `p95_volatility` checks `max - min` latency over the trailing `window_days` observations including today and fires on the first day it exceeds `max_range_ms`.
  To eliminate IEEE-754 floating-point boundary errors—like `0.29 * 100` evaluating to `28.999999999999996`—all threshold math uses exact `Decimal` arithmetic."

- **3:45 – 5:00 | Live Demo & Testing:**
  *(Run `python main.py telemetry.csv rules.json` and `pytest -v`.)*
  "Notice that `telemetry.csv` intentionally includes out-of-order dates, yet the monitor sorts each endpoint independently and produces the exact four expected alerts aligned by column. Our `pytest` suite has 164 unit and subprocess integration tests covering exact boundary equality, incomplete windows, missing calendar dates, cooldown semantics, threshold-crossing suppression, zero-alert runs, and malformed inputs."

- **5:00 – 6:00 | Edge Cases & Wrap-Up:**
  "Key design choices—such as cooldown-based `sla_breach` alerting with inclusive boundary, observation-based rolling windows when calendar dates are missing, duplicate rejection, and numeric-first rule ID sorting—are documented in `README.md`. Thank you, and I'd be happy to walk through any module or answer questions."
