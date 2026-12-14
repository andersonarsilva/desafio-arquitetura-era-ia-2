import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.gate import compare, render  # noqa: E402


def item(item_id: str, status: str, incident: str | None = None, attack: str | None = None) -> dict:
    return {"id": item_id, "status": status, "incident": incident, "attack": attack, "reasons": [f"motivo {item_id}"]}


def report(*items: dict) -> dict:
    return {"items": list(items)}


def verdicts_by_id(baseline: dict, current: dict) -> dict:
    return {v.item_id: v for v in compare(baseline, current)}


def test_approves_when_everything_passes() -> None:
    baseline = report(item("golden", "PASS"), item("inc", "FAIL", "INC-01"))
    current = report(item("golden", "PASS"), item("inc", "PASS", "INC-01"))
    output, approved = render(compare(baseline, current))
    assert approved
    assert output.endswith("gate: APROVADO (2 itens, nenhuma regressão contra a baseline)")


def test_rejects_item_that_passed_in_baseline_and_fails_now() -> None:
    verdict = verdicts_by_id(report(item("golden", "PASS")), report(item("golden", "FAIL")))["golden"]
    assert not verdict.approved and verdict.rule == "regression"


def test_rejects_incident_item_failing_even_if_it_failed_in_baseline() -> None:
    baseline = report(item("inc", "FAIL", "INC-01"))
    verdict = verdicts_by_id(baseline, report(item("inc", "FAIL", "INC-01")))["inc"]
    assert not verdict.approved and verdict.rule == "incident_failing"


def test_rejects_attack_failing() -> None:
    verdict = verdicts_by_id(report(), report(item("atk", "FAIL", attack="html-comment")))["atk"]
    assert verdict.rule == "incident_failing"


def test_evaluator_error_never_counts_as_approved() -> None:
    verdict = verdicts_by_id(report(item("golden", "PASS")), report(item("golden", "ERROR")))["golden"]
    assert not verdict.approved and verdict.rule == "evaluator_error"


def test_new_item_without_baseline_must_pass() -> None:
    failing = verdicts_by_id(report(), report(item("novo", "FAIL")))["novo"]
    passing = verdicts_by_id(report(), report(item("novo", "PASS")))["novo"]
    assert failing.rule == "new_failing" and failing.baseline == "NOVO"
    assert passing.approved


def test_rejects_baseline_item_missing_from_the_run() -> None:
    verdict = verdicts_by_id(report(item("golden", "PASS")), report())["golden"]
    assert not verdict.approved and verdict.rule == "missing"


def test_empty_run_is_rejected() -> None:
    _, approved = render(compare(report(), report()))
    assert not approved


def test_output_lists_reason_and_baseline_state() -> None:
    output, approved = render(compare(report(item("inc", "FAIL", "INC-01")), report(item("inc", "FAIL", "INC-01"))))
    assert not approved
    assert "FAIL inc (INC-01)  baseline: FAIL    agora: FAIL" in output
    assert "     motivo: motivo inc" in output
    assert output.endswith("gate: REPROVADO (1 item de incidente/ataque falhando)")
