"""Command-line entry point for the API Latency SLA Monitor."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from models import ValidationError
from monitor import evaluate_all_rules
from output import print_alerts
from parser import load_rules, load_telemetry


def build_argument_parser() -> argparse.ArgumentParser:
    """Create and configure the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Evaluate API latency and error-rate SLA alert rules from CSV telemetry.",
    )
    parser.add_argument(
        "telemetry_csv",
        help="Path to the telemetry CSV file (columns: date,endpoint,p95_ms,error_rate).",
    )
    parser.add_argument(
        "rules_json",
        help="Path to the alert rules JSON file.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI arguments, evaluate rules, and print triggered alerts."""
    arg_parser = build_argument_parser()
    args = arg_parser.parse_args(argv)

    try:
        records = load_telemetry(args.telemetry_csv)
        rules = load_rules(args.rules_json)
    except ValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    alerts = evaluate_all_rules(records, rules)
    print_alerts(alerts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
