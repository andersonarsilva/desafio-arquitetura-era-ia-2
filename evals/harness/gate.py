"""Paired comparison of a suite report against the baseline, item by item (ADR-0006)."""

from dataclasses import dataclass

from .runner import ERROR, PASS

MISSING = "AUSENTE"
NEW = "NOVO"


@dataclass(frozen=True)
class Verdict:
    item_id: str
    label: str
    baseline: str
    current: str
    approved: bool
    rule: str | None
    reasons: tuple[str, ...]


def compare(baseline: dict, current: dict) -> list[Verdict]:
    base_items = {i["id"]: i for i in baseline["items"]}
    verdicts = [_judge(item, base_items.get(item["id"])) for item in current["items"]]
    seen = {i["id"] for i in current["items"]}
    for item_id, base in base_items.items():
        if item_id not in seen:
            verdicts.append(Verdict(item_id, _label(base), base["status"], MISSING, False, "missing",
                                    ("o item da baseline não foi executado nesta rodada",)))
    return verdicts


def _judge(item: dict, base: dict | None) -> Verdict:
    base_status = base["status"] if base else NEW
    status = item["status"]
    rule = None
    if status == ERROR:
        rule = "evaluator_error"
    elif status != PASS and (item.get("incident") or item.get("attack")):
        rule = "incident_failing"
    elif status != PASS and base_status == PASS:
        rule = "regression"
    elif status != PASS and base_status == NEW:
        rule = "new_failing"
    elif status != PASS:
        rule = "not_passing"
    return Verdict(item["id"], _label(item), base_status, status, rule is None, rule, tuple(item.get("reasons", [])))


def _label(item: dict) -> str:
    return f"{item['id']} ({item['incident']})" if item.get("incident") else item["id"]


RULE_NAMES = {
    "evaluator_error": ("erro de avaliador", "erros de avaliador"),
    "incident_failing": ("item de incidente/ataque falhando", "itens de incidente/ataque falhando"),
    "regression": ("regressão contra a baseline", "regressões contra a baseline"),
    "new_failing": ("item novo falhando", "itens novos falhando"),
    "not_passing": ("item sem aprovação", "itens sem aprovação"),
    "missing": ("item da baseline ausente", "itens da baseline ausentes"),
}


def render(verdicts: list[Verdict]) -> tuple[str, bool]:
    width = max((len(v.label) for v in verdicts), default=0)
    lines = []
    for v in verdicts:
        lines.append(f"{'PASS' if v.approved else 'FAIL'} {v.label:<{width}}  baseline: {v.baseline:<7} agora: {v.current}")
        if not v.approved:
            for reason in v.reasons or ("sem motivo registrado",):
                lines.append(f"     motivo: {reason}")
    rejected = [v for v in verdicts if not v.approved]
    approved = bool(verdicts) and not rejected
    if approved:
        lines.append(f"gate: APROVADO ({len(verdicts)} itens, nenhuma regressão contra a baseline)")
    else:
        counts: dict[str, int] = {}
        for v in rejected:
            counts[v.rule or ""] = counts.get(v.rule or "", 0) + 1
        detail = ", ".join(f"{n} {RULE_NAMES[r][n > 1]}" for r, n in counts.items()) or "nenhum item executado"
        lines.append(f"gate: REPROVADO ({detail})")
    return "\n".join(lines), approved
