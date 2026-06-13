import json
import sys

from .agent import InvestmentBankingAgent


def _load_input(argv):
    if len(argv) > 1:
        with open(argv[1], "r", encoding="utf-8") as file:
            return json.load(file)

    payload = sys.stdin.read().strip()
    if not payload:
        raise ValueError("Provide an input JSON file path or pipe JSON via stdin")
    return json.loads(payload)


def main():
    try:
        payload = _load_input(sys.argv)
        result = InvestmentBankingAgent().run(payload)
        sys.stdout.write(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        sys.stderr.write(json.dumps({"error": str(exc)}, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
