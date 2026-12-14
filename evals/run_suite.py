"""Runs the evaluation suite through the edge and writes a JSON report.

Usage: python3 evals/run_suite.py [--out PATH]
"""

import argparse
import sys
from pathlib import Path

from harness.report import run_suite, write_report


def main() -> int:
    parser = argparse.ArgumentParser(description="Roda a suíte de avaliação contra o ambiente do compose.")
    parser.add_argument("--out", type=Path, help="caminho do relatório (padrão: evals/reports/report-<run_id>.json)")
    args = parser.parse_args()

    report = run_suite()
    path = write_report(report, args.out)
    summary = report["summary"]
    print(f"\n{summary['total']} itens: {summary['PASS']} PASS, {summary['FAIL']} FAIL, {summary['ERROR']} ERROR")
    print(f"relatório: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
