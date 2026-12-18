"""Command-line entry point.

Usage:
    python -m investment_banking_agent data/sample_input.json
    python -m investment_banking_agent data/sample_input.json --output out.json
    cat data/sample_input.json | python -m investment_banking_agent
"""

import argparse
import json
import sys
from typing import List, Optional

from .agent import InvestmentBankingAgent


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="investment_banking_agent",
        description=(
            "Run the deterministic investment-banking research and "
            "valuation workflow on a JSON input file (or stdin)."
        ),
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="Path to input JSON file. Omit to read JSON from stdin.",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Write JSON output to this file instead of stdout.",
    )
    return parser.parse_args(argv)


def _load_input(path: Optional[str]):
    if path:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    payload = sys.stdin.read().strip()
    if not payload:
        raise ValueError("Provide an input JSON file path or pipe JSON via stdin")
    return json.loads(payload)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    try:
        payload = _load_input(args.input)
        result = InvestmentBankingAgent().run(payload)
        rendered = json.dumps(result, indent=2) + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as file:
                file.write(rendered)
        else:
            sys.stdout.write(rendered)
        return 0
    except Exception as exc:
        sys.stderr.write(json.dumps({"error": str(exc)}, indent=2) + "\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
