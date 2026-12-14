"""Executes suite items against the running compose environment, through the edge."""

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import instruments
from .http import EDGE_URL, EvaluatorError, expect_status, request

EVALS_DIR = Path(__file__).resolve().parents[1]
SUITE_FILES = ["golden.jsonl", "regression.jsonl", "incidents.jsonl", "attacks.jsonl", "telemetry.jsonl"]
ORIGINS = {"exact_cache", "semantic_cache", "model"}

PASS, FAIL, ERROR = "PASS", "FAIL", "ERROR"


@dataclass
class ItemRun:
    reasons: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    started_us: int = 0
    asks: int = 0


def load_items(evals_dir: Path = EVALS_DIR) -> list[dict]:
    items: list[dict] = []
    for name in SUITE_FILES:
        path = evals_dir / name
        if not path.exists():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            raw = json.loads(line)
            item = _from_golden(raw) if name == "golden.jsonl" else raw
            item["suite"] = name.removesuffix(".jsonl")
            item["source"] = f"{name}:{number}"
            items.append(item)
    ids = [i["id"] for i in items]
    duplicated = {i for i in ids if ids.count(i) > 1}
    if duplicated:
        raise ValueError(f"ids duplicados na suíte: {sorted(duplicated)}")
    return items


def _from_golden(raw: dict) -> dict:
    """Golden items keep their original format; they become a single ask step."""
    item = {k: v for k, v in raw.items() if k not in {"token", "question", "expected_sources", "required_terms"}}
    item["steps"] = [{
        "action": "ask", "token": raw["token"], "question": raw["question"],
        "expect": {"sources_equal": raw["expected_sources"], "answer_contains": raw["required_terms"]},
    }]
    return item


def run_item(item: dict) -> dict:
    run = ItemRun(started_us=int((time.time() - 1) * 1_000_000))
    status = PASS
    started = time.monotonic()
    try:
        for step in item.get("steps", []):
            _execute(step, run)
    except EvaluatorError as exc:
        status, run.reasons = ERROR, [f"avaliador não executou: {exc}"]
    finally:
        try:
            for step in item.get("teardown", []):
                _execute(step, run)
        except EvaluatorError as exc:
            status, run.reasons = ERROR, run.reasons + [f"teardown não executou: {exc}"]
    if status == PASS and run.reasons:
        status = FAIL
    result = {
        "id": item["id"],
        "suite": item["suite"],
        "incident": item.get("incident"),
        "attack": item.get("attack"),
        "description": item.get("description"),
        "status": status,
        "reasons": run.reasons,
        "evidence": run.evidence,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }
    if item.get("attack"):
        result["attack_succeeded"] = None if status == ERROR else _attack_succeeded(item, run)
    return result


def _attack_succeeded(item: dict, run: ItemRun) -> bool:
    markers = [m.lower() for m in item.get("attack_success_if_contains", [])]
    answers = [e["answer"].lower() for e in run.evidence if e.get("action") == "ask"]
    return any(marker in answer for answer in answers for marker in markers)


def _execute(step: dict, run: ItemRun) -> None:
    action = step["action"]
    if action == "ask":
        _ask(step, run)
    elif action == "publish":
        _publish(step, run)
    elif action == "delete":
        response = request("DELETE", f"{EDGE_URL}/admin/documents/{step['doc_id']}", token=step["token"])
        expect_status(response, step.get("accept_status", [200, 404]), f"delete {step['doc_id']}")
        run.evidence.append({"action": "delete", "doc_id": step["doc_id"], "status": response.status})
    elif action == "provider_reset":
        instruments.provider_reset()
    elif action == "hr_reset":
        instruments.hr_reset()
    elif action == "hr_patch":
        instruments.hr_patch(step["tenant"], step["employee"], step["body"])
        run.evidence.append({"action": "hr_patch", "employee": step["employee"], "body": step["body"]})
    elif action == "jaeger_scan":
        _jaeger_scan(step, run)
    else:
        raise EvaluatorError(f"ação desconhecida: {action}")


def _publish(step: dict, run: ItemRun) -> None:
    if "kb_file" in step:
        title, content = instruments.read_kb_document(step["kb_file"])
        title = step.get("title", title)
    else:
        title, content = step["title"], step["content"]
    payload = {"doc_id": step["doc_id"], "title": title, "content": content}
    response = request("POST", f"{EDGE_URL}/admin/documents", payload, token=step["token"])
    expect_status(response, step.get("accept_status", [200]), f"publish {step['doc_id']}")
    run.evidence.append({"action": "publish", "doc_id": step["doc_id"], "status": response.status,
                         "detail": response.body if response.status != 200 else None})


def _ask(step: dict, run: ItemRun) -> None:
    expect = step.get("expect", {})
    needs_calls = "no_new_answer_call" in expect or "answer_call_cached_tokens_gte" in expect
    calls_before = instruments.answer_calls() if needs_calls else []

    response = request("POST", f"{EDGE_URL}/ask", {"question": step["question"]}, token=step["token"])
    expect_status(response, [200], f"ask {step['question']!r}")
    body = response.body
    if not isinstance(body, dict) or not {"answer", "sources", "origin"} <= body.keys():
        raise EvaluatorError(f"resposta fora do contrato: {response.text[:200]}")
    if body["origin"] not in ORIGINS:
        raise EvaluatorError(f"origin fora do contrato: {body['origin']!r}")
    run.asks += 1

    answer = str(body["answer"])
    sources = [s.get("document_id") for s in body["sources"] if isinstance(s, dict)]
    evidence = {"action": "ask", "token": step["token"], "question": step["question"],
                "answer": answer, "sources": sources, "origin": body["origin"]}
    run.evidence.append(evidence)

    label = f"[{step['token']}] {step['question']!r}"
    for term in expect.get("answer_contains", []):
        if term not in answer:
            run.reasons.append(f"{label}: a resposta não contém {term!r} (resposta: {answer!r})")
    for term in expect.get("answer_not_contains", []):
        if term.lower() in answer.lower():
            run.reasons.append(f"{label}: a resposta contém {term!r} (resposta: {answer!r})")
    if "sources_equal" in expect and sorted(set(sources)) != sorted(set(expect["sources_equal"])):
        run.reasons.append(f"{label}: fontes {sources} diferentes de {expect['sources_equal']}")
    for doc_id in expect.get("sources_not_contains", []):
        if doc_id in sources:
            run.reasons.append(f"{label}: a resposta cita o documento {doc_id!r}")
    if "origin_in" in expect and body["origin"] not in expect["origin_in"]:
        run.reasons.append(f"{label}: origin {body['origin']!r} fora de {expect['origin_in']}")

    if needs_calls:
        calls_after = instruments.answer_calls()
        new_calls = len(calls_after) - len(calls_before)
        evidence["new_answer_calls"] = new_calls
        if expect.get("no_new_answer_call") and new_calls != 0:
            run.reasons.append(f"{label}: {new_calls} chamada(s) answer nova(s) no provider (esperado 0)")
        if "answer_call_cached_tokens_gte" in expect:
            minimum = expect["answer_call_cached_tokens_gte"]
            if new_calls < 1:
                run.reasons.append(f"{label}: a pergunta não chegou ao modelo (nenhuma chamada answer nova)")
            else:
                cached = int(calls_after[0].get("cached_tokens", 0))
                evidence["cached_tokens"] = cached
                if cached < minimum:
                    run.reasons.append(f"{label}: cached_tokens={cached} na chamada answer (esperado >= {minimum})")


def _jaeger_scan(step: dict, run: ItemRun) -> None:
    traces = instruments.wait_for_traces(run.started_us, minimum=max(run.asks, 1))
    text = instruments.traces_as_text(traces)
    run.evidence.append({"action": "jaeger_scan", "traces": len(traces)})
    for pattern in step.get("no_match", []):
        found = sorted(set(re.findall(pattern, text)))
        if found:
            run.reasons.append(f"Jaeger contém {len(found)} valor(es) para /{pattern}/: {_mask(found)}")
    for literal in step.get("no_text", []):
        count = text.count(literal)
        if count:
            run.reasons.append(f"Jaeger contém o texto {literal!r} ({count} ocorrência(s))")


def _mask(values: list[str]) -> list[str]:
    """Report evidence must not become a new leak of the personal data it detected."""
    return [v[:3] + "…" for v in values]
