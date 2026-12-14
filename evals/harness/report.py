import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .runner import ERROR, EVALS_DIR, FAIL, PASS, load_items, run_item

REPORTS_DIR = EVALS_DIR / "reports"
REPORT_VERSION = 1


def run_suite(log=print) -> dict:
    started_at = datetime.now(timezone.utc)
    results = []
    for item in load_items():
        result = run_item(item)
        tag = f" ({result['incident']})" if result["incident"] else ""
        log(f"{result['status']:5} {result['id']}{tag}")
        results.append(result)
    return {
        "report_version": REPORT_VERSION,
        "run_id": started_at.strftime("%Y%m%dT%H%M%SZ"),
        "git_sha": _git_sha(),
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "summary": {s: sum(1 for r in results if r["status"] == s) for s in (PASS, FAIL, ERROR)} | {"total": len(results)},
        "items": results,
    }


def write_report(report: dict, out: Path | None = None) -> Path:
    path = out or REPORTS_DIR / f"report-{report['run_id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    path.write_text(content, encoding="utf-8")
    if out is None:
        (REPORTS_DIR / "latest.json").write_text(content, encoding="utf-8")
    return path


def read_report(path: Path) -> dict:
    report = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or not isinstance(report.get("items"), list):
        raise ValueError(f"relatório inválido: {path}")
    return report


def _git_sha() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=EVALS_DIR, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
