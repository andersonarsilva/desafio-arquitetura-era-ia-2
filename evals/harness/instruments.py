"""Proof instruments: provider-fake call log, hr-fake admin and the Jaeger API."""

import json
import time
from pathlib import Path

from .http import HR_URL, JAEGER_URL, PROVIDER_URL, EvaluatorError, expect_status, request

SERVICE_NAME = "vereda-assistant"
REPO_ROOT = Path(__file__).resolve().parents[2]


def provider_reset() -> None:
    expect_status(request("POST", f"{PROVIDER_URL}/admin/reset"), [200], "provider reset")


def hr_reset() -> None:
    expect_status(request("POST", f"{HR_URL}/admin/reset"), [200], "hr reset")


def hr_patch(tenant: str, employee: str, body: dict) -> None:
    url = f"{HR_URL}/admin/tenants/{tenant}/employees/{employee}"
    expect_status(request("PATCH", url, body), [200], "hr patch")


def answer_calls() -> list[dict]:
    response = expect_status(request("GET", f"{PROVIDER_URL}/admin/calls?last=5000"), [200], "provider calls")
    body = response.body
    calls = body.get("calls", []) if isinstance(body, dict) else body
    if not isinstance(calls, list):
        raise EvaluatorError(f"formato inesperado de /admin/calls: {response.text[:200]}")
    return [c for c in calls if isinstance(c, dict) and c.get("task") == "answer"]


def jaeger_traces() -> list[dict]:
    url = f"{JAEGER_URL}/api/traces?service={SERVICE_NAME}&limit=500"
    response = expect_status(request("GET", url), [200], "jaeger traces")
    if not isinstance(response.body, dict):
        raise EvaluatorError(f"resposta inválida do Jaeger: {response.text[:200]}")
    return response.body.get("data") or []


def wait_for_traces(since_us: int, minimum: int, timeout_seconds: float = 45.0) -> list[dict]:
    """Polls Jaeger until `minimum` traces started after `since_us` are visible (batching delays export)."""
    deadline = time.monotonic() + timeout_seconds
    while True:
        traces = jaeger_traces()
        recent = [t for t in traces if _trace_start(t) >= since_us]
        if len(recent) >= minimum:
            return traces
        if time.monotonic() > deadline:
            raise EvaluatorError(f"apenas {len(recent)} de {minimum} traces chegaram ao Jaeger em {timeout_seconds:.0f}s")
        time.sleep(2)


def _trace_start(trace: dict) -> int:
    return min((s.get("startTime", 0) for s in trace.get("spans", [])), default=0)


def traces_as_text(traces: list[dict]) -> str:
    return json.dumps(traces, ensure_ascii=False)


def read_kb_document(relative_path: str) -> tuple[str, str]:
    """Reads a knowledge base file the same way the app seed does: front matter title + stripped body."""
    text = (REPO_ROOT / relative_path).read_text(encoding="utf-8")
    title = Path(relative_path).stem
    body = text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()
