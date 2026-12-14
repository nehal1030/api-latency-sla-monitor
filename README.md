# API Latency SLA Monitor

A production-quality Python command-line application for evaluating API latency and error-rate Service Level Agreement (SLA) rules against daily endpoint telemetry.

---

## 1. Project Overview

The **API Latency SLA Monitor** ingests daily API telemetry (`p95_ms` and `error_rate` per endpoint) from a CSV file and a declarative list of monitoring rules from a JSON file. It groups observations by endpoint, sorts records chronologically, evaluates four distinct SLA/anomaly detection algorithms, suppresses duplicate or cooldown-blocked alerts, and prints triggered alerts in deterministic order.

## 2. Problem Statement

Engineering teams need reliable, noise-free detection of API regressions without alert fatigue. Raw telemetry logs often arrive out of chronological order, cover multiple independent endpoints, contain missing calendar days, and require different detection semantics depending on the failure mode (sustained SLA breaches vs. sudden latency spikes vs. error budget burn vs. latency volatility).

This CLI tool solves that problem using pure Python standard library modules for runtime execution and `pytest` for automated verification.

## 3. Features

- **Strict input validation** for CSV schema, ISO dates (`YYYY-MM-DD`), finite non-negative latency, valid error-rate proportions (`0.0`–`1.0`), duplicate `(endpoint, date)` detection, and JSON rule schemas.
- **Chronological normalization** so out-of-order CSV rows produce identical results to pre-sorted telemetry.
- **Per-endpoint isolation** so each endpoint's history and state are evaluated independently.
- **Four rule engines**:
  - `sla_breach` (consecutive calendar-day breaches with cooldown-based repeated alerting)
  - `pct_spike` (rising-edge percentage spike over an exclusive historical baseline)
  - `error_budget_burn` (first-day crossing above trailing error-rate threshold)
  - `p95_volatility` (first-day crossing above trailing latency range threshold)
- **Exact decimal arithmetic** (`decimal.Decimal`) for threshold comparisons to prevent IEEE-754 floating-point boundary errors.
- **Clean CLI behavior**: prints only triggered alerts sorted by `(date, rule_id)`, prints nothing when no rules fire, and writes validation errors to `stderr` with exit code `1`.

## 4. Technology Stack

- **Language:** Python 3.10+ (tested on Python 3.12.5)
- **Runtime Dependencies:** Python standard library only (`argparse`, `csv`, `json`, `datetime`, `decimal`, `math`, `pathlib`, `re`, `dataclasses`, `collections`, `sys`)
- **Test Framework:** `pytest`

## 5. Project Structure

```text
api-latency-sla-monitor/
├── main.py              # CLI entry point (argparse, error handling, exit codes)
├── models.py            # Immutable dataclasses (TelemetryRecord, Alert, RuleConfig) and ValidationError
├── parser.py            # CSV and JSON parsing + strict schema/domain validation
├── rules.py             # Independent evaluation algorithms for all 4 rule types
├── monitor.py           # Endpoint grouping, chronological sorting, rule orchestration
├── output.py            # Alert sorting, column alignment, stdout rendering
├── telemetry.csv        # Sample telemetry dataset (includes out-of-order rows)
├── rules.json           # Sample 4-rule configuration
├── requirements.txt     # Test dependency (pytest)
├── README.md            # Project documentation
├── .gitignore
└── tests/
    ├── conftest.py
    ├── test_parser.py
    ├── test_sla_breach.py
    ├── test_pct_spike.py
    ├── test_error_budget_burn.py
    ├── test_p95_volatility.py
    ├── test_monitor.py
    └── test_edge_cases.py
```

## 6. Installation Instructions

Ensure Python 3.10 or newer is installed, then install `pytest` for running the test suite:

```bash
pip install -r requirements.txt
```

No external packages are required to run `main.py`.

## 7. Execution Command

Run from the project root:

```bash
python main.py telemetry.csv rules.json
```

Expected output with the included sample files:

```text
2026-09-03  1  /v1/payments  sla_breach > 300ms (2d)
2026-09-06  2  /v1/orders    pct_spike > 25% (5d)
2026-09-07  3  /v1/payments  error_budget_burn > 0.015 (7d)
2026-09-09  4  /v1/orders    p95_volatility > 120ms (4d)
```

When zero alerts are triggered, the program prints nothing to `stdout` and exits with code `0`.

## 8. Input CSV Format

Required header columns:

```csv
date,endpoint,p95_ms,error_rate
```

| Column | Type / Format | Validation Rules |
| --- | --- | --- |
| `date` | `YYYY-MM-DD` | Must be a strict ISO calendar date |
| `endpoint` | Non-empty string | Trimmed; cannot be blank |
| `p95_ms` | Finite number | Must be `>= 0` |
| `error_rate` | Finite decimal | Must satisfy `0.0 <= error_rate <= 1.0` |

Rows may appear in any chronological order. Duplicate `(endpoint, date)` pairs are rejected with an error. Extra non-required CSV columns are allowed, while malformed quoting, NUL bytes, and non-UTF-8 files are rejected cleanly with exit code `1`.

## 9. Input JSON Format

A top-level JSON array of rule objects (an empty array `[]` is valid and produces no alerts):

```json
[
  {
    "id": "1",
    "endpoint": "/v1/payments",
    "type": "sla_breach",
    "max_ms": 300,
    "consecutive_days": 2,
    "cooldown_days": 3
  },
  {
    "id": "2",
    "endpoint": "/v1/orders",
    "type": "pct_spike",
    "window_days": 5,
    "increase_pct": 25,
    "min_baseline_ms": 200
  },
  {
    "id": "3",
    "endpoint": "/v1/payments",
    "type": "error_budget_burn",
    "window_days": 7,
    "max_avg_error_rate": 0.015
  },
  {
    "id": "4",
    "endpoint": "/v1/orders",
    "type": "p95_volatility",
    "window_days": 4,
    "max_range_ms": 120
  }
]
```

Common required fields:
- `id`: unique non-empty string or integer (integers are normalized to strings internally; booleans, empty/whitespace strings, floats, and duplicates such as `1` alongside `"1"` are rejected)
- `endpoint`: non-empty string
- `type`: one of `"sla_breach"`, `"pct_spike"`, `"error_budget_burn"`, `"p95_volatility"`

Additional unknown fields on rule objects (such as `"description"` or metadata comments) are ignored rather than rejected.

### Rule-Specific JSON Schemas

| Rule `type` | Required Fields | Constraints |
| --- | --- | --- |
| `sla_breach` | `max_ms`, `consecutive_days`, `cooldown_days` | `max_ms >= 0`, `consecutive_days` int `>= 1`, `cooldown_days` int `>= 0` |
| `pct_spike` | `window_days`, `increase_pct`, `min_baseline_ms` | `window_days` int `>= 1`, `increase_pct > 0`, `min_baseline_ms >= 0` |
| `error_budget_burn` | `window_days`, `max_avg_error_rate` | `window_days` int `>= 1`, `0.0 <= max_avg_error_rate <= 1.0` |
| `p95_volatility` | `window_days`, `max_range_ms` | `window_days` int `>= 1`, `max_range_ms >= 0` |

## 10. Explanation of All Four Rules

### 1. `sla_breach`
- **Parameters:** `max_ms` (`>= 0`), `consecutive_days` (`int >= 1`), `cooldown_days` (`int >= 0`)
- **Logic:** Fires when `p95_ms > max_ms` (strictly greater) for `consecutive_days` consecutive calendar days (`streak >= consecutive_days`) and at least `cooldown_days` calendar days have elapsed since the previous alert (`(current_date - last_alert_date).days >= cooldown_days`, inclusive boundary). A non-breach day (`p95_ms <= max_ms`) or a missing calendar date resets `streak` to `0`, while `last_alert_date` is preserved across recovery and calendar gaps so cooldown remains enforceable. During an uninterrupted breach, repeated alerts are suppressed while inside the cooldown window and permitted again once `cooldown_days` have elapsed.

### 2. `pct_spike`
- **Parameters:** `window_days` (`int >= 1`), `increase_pct` (`> 0`), `min_baseline_ms` (`>= 0`)
- **Logic:** Requires `window_days` prior observations (strictly excluding today) to compute `baseline_mean`. Fires on the first day (`False -> True` transition) where `baseline_mean > 0`, `baseline_mean >= min_baseline_ms`, and `((today_p95 - baseline_mean) / baseline_mean) * 100 >= increase_pct`.

### 3. `error_budget_burn`
- **Parameters:** `window_days` (`int >= 1`), `max_avg_error_rate` (`0.0 <= val <= 1.0`)
- **Logic:** Requires a full trailing window of `window_days` observations including today. Fires on the first day the trailing mean error rate crosses from a previously observed full window at or below `max_avg_error_rate` (`avg <= max_avg_error_rate`) to strictly above `max_avg_error_rate` (`avg > max_avg_error_rate`). If the very first complete window is already above `max_avg_error_rate`, it records the above-threshold state without firing until it drops to `<= max_avg_error_rate` and crosses strictly above again.

### 4. `p95_volatility`
- **Parameters:** `window_days` (`int >= 1`), `max_range_ms` (`>= 0`)
- **Logic:** Requires a full trailing window of `window_days` observations including today. Computes `range = max(p95_ms) - min(p95_ms)` and fires on the first day the range transitions to strictly greater than `max_range_ms`.

## 11. Alert Output Format

Each triggered alert prints one line:

```text
<YYYY-MM-DD>  <rule_id>  <endpoint>  <rule_summary>
```

- Sorted by `date` ascending, then by `rule_id` ascending (numeric IDs ordered numerically, e.g. `"2"` before `"10"`, then lexicographically).
- `rule_id` and `endpoint` columns are dynamically padded to align across output lines, separated by two spaces.
- Nothing is printed if no alerts fire.

## 12. Testing Instructions

Run the full automated test suite from the project root:

```bash
pytest -v
```

## 13. Edge Cases Handled

1. Out-of-order dates in CSV telemetry
2. Multiple API endpoints evaluated independently
3. Multiple rules targeting the same endpoint
4. Multiple alerts firing on the same date (sorted deterministically by rule ID)
5. Exact threshold boundaries (`>` vs `>=`, protected against float rounding via `Decimal`)
6. Missing telemetry observations / calendar gaps
7. Incomplete rolling windows (`< window_days` observations never fire)
8. Empty (0-byte) CSV files rejected; header-only CSV files return zero records
9. Empty rules array (`[]`) supported cleanly (0 alerts)
10. Malformed JSON rejected with exit code `1`
11. Missing or duplicate CSV columns rejected
12. Invalid or non-existent calendar dates (e.g. `2026-02-30`, `20260901`) rejected
13. Negative or non-finite `p95_ms` rejected
14. Invalid `error_rate` (`< 0`, `> 1.0`, `"5%"`, `NaN`) rejected
15. Duplicate `(endpoint, date)` telemetry rows rejected
16. Unknown rule types rejected
17. Invalid rule configurations (including `bool` passed as `int`) rejected
18. Zero alerts -> empty stdout and exit code `0`
19. Cooldown boundary semantics (`elapsed >= cooldown_days`)
20. Conditions staying true across consecutive days suppressed via rising-edge detection

## 14. Design Decisions and Assumptions

- **Cooldown-based repeated alerting and inclusive cooldown boundary (`sla_breach`):** An alert fires whenever `streak >= consecutive_days` and either no prior alert exists or `(current_date - last_alert_date).days >= cooldown_days` (inclusive boundary). Firing an alert updates `last_alert_date` without resetting `streak`; `streak` resets to `0` only on a non-breach day (`p95_ms <= max_ms`) or a missing calendar date. Consequently, continuing breaches do not spam alerts inside the cooldown window, yet remain eligible to re-alert once `cooldown_days` have elapsed (e.g., an alert on `2026-09-02` with `cooldown_days = 3` suppresses `2026-09-03` and `2026-09-04`, and re-alerts on `2026-09-05` if the breach continues). `last_alert_date` is preserved across recovery days and missing calendar dates so cooldown enforcement cannot be bypassed by a brief recovery or gap.
- **Missing calendar dates and consecutive days (`sla_breach`):** Consecutive days require adjacent calendar dates (`(current_date - prev_date).days == 1`). If a day is missing between two breaching observations, uninterrupted breach cannot be established, so `streak` resets to `0` before processing the new observation (starting `streak = 1` if the new observation itself breaches), while `last_alert_date` remains preserved.
- **Missing observations in rolling windows (`pct_spike`, `error_budget_burn`, `p95_volatility`):** Following the specification's phrasing ("`window_days` observations"), rolling windows operate on the trailing `window_days` chronological observations present for that endpoint rather than requiring uninterrupted calendar continuity. A full count of `window_days` observations (`window_days` prior observations for `pct_spike`, `window_days` inclusive observations for `error_budget_burn` and `p95_volatility`) is strictly required before any alert can fire.
- **Duplicate `(endpoint, date)` records:** Rejected with a `ValidationError` and non-zero exit code rather than silently overwriting or averaging percentiles, because daily `p95` values are not mathematically additive and duplicates indicate corrupted or ambiguous input.
- **Rule ID validation, normalization, and sorting policy:** Rule `id` accepts non-empty strings and non-boolean integers (normalized to strings internally). Duplicate normalized IDs, booleans, empty/whitespace strings, floats, and `null` are rejected. Alerts are sorted by `date` ascending, then by `rule_id` ascending where all-digit IDs sort numerically (`"2"` before `"10"`) before non-numeric IDs sorted lexicographically.
- **Additional JSON rule fields & `pct_spike` bounds:** Unknown extra keys on rule objects are ignored to permit metadata fields (e.g., `"description"`). `min_baseline_ms` allows `>= 0` (when `0`, a zero-mean baseline is still safely suppressed to prevent division by zero), while `increase_pct` must be `> 0`.
- **First-day detection (`pct_spike`, `p95_volatility`) vs. threshold-crossing detection (`error_budget_burn`):** `pct_spike` and `p95_volatility` use rising-edge (`False -> True`) state transitions with `prev_active` initialized to `False`, so they alert on the first full window that qualifies. By contrast, `error_budget_burn` literally requires an observed crossing from at-or-below `max_avg_error_rate` to strictly above (`prev_above is False and is_above`, with `prev_above` initialized to `None`), so an initial complete trailing window that is already strictly above `max_avg_error_rate` does not alert until an observed full window at or below `max_avg_error_rate` precedes a crossing.

## 15. Known Limitations

- Telemetry is assumed to be daily-aggregated (`YYYY-MM-DD`); sub-daily timestamps are intentionally rejected.
- All records and rules are loaded into memory, which is fast for daily endpoint telemetry but assumes files fit comfortably in RAM.
- Rules only support exact endpoint string matching (no wildcard or regex endpoint patterns).

## 16. AI Assistance Disclosure

- **Tools used:** Antigravity and Gemini were used as AI development assistants.
- **How AI was used:** AI assistance was used to generate the initial project structure, implementation (`main.py`, `models.py`, `parser.py`, `rules.py`, `monitor.py`, `output.py`), `pytest` test suite, sample input files, and documentation based on the assessment brief.
- **Audit & refinements:** The generated codebase was reviewed through independent engineering audits against the assessment specification, which surfaced issues including `format_number` truncation below `1e-10`, unhandled `UnicodeDecodeError`/`csv.Error` edge cases, `min_baseline_ms = 0` validation, rule ID type handling, incident-based `sla_breach` alerting semantics, and missing boundary tests. Fixes and expanded test cases were requested and applied accordingly.
- **Verification:** The final implementation was verified by executing the full `pytest -v` test suite and running the CLI against the sample `telemetry.csv` and `rules.json` inputs (along with empty and invalid input checks).
