"""Quality gate: runs the suite and compares each item with the v1 baseline.

Usage: python3 evals/gate.py [--baseline PATH] [--report PATH]
Exit code 0 only when every item is approved; 1 otherwise (including evaluator errors).
"""

import argparse
import sys
from pathlib import Path

from harness.gate import compare, render
from harness.report import read_report, run_suite, write_report
from harness.runner import EVALS_DIR

DEFAULT_BASELINE = EVALS_DIR / "baselines" / "v1-baseline.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate de qualidade pareado contra a baseline.")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--report", type=Path, help="compara um relatório existente em vez de rodar a suíte")
    args = parser.parse_args()

    try:
        baseline = read_report(args.baseline)
    except (OSError, ValueError) as exc:
        print(f"gate: REPROVADO (baseline ilegível: {exc})")
        return 1

    if args.report:
        current = read_report(args.report)
    else:
        print("rodando a suíte...\n")
        current = run_suite(log=lambda line: None)
        print(f"relatório: {write_report(current)}\n")

    output, approved = render(compare(baseline, current))
    print(output)
    return 0 if approved else 1


if __name__ == "__main__":
    sys.exit(main())
