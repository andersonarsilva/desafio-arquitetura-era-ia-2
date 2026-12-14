"""What may reach the model and the employee, decided outside the model (ADR-0004).

The same rules guard two trust boundaries: documents published by HR (rejected with 422) and the model output
(replaced by a safe answer). Rules describe what is never acceptable for an HR assistant, not the shape of
known attacks: hidden content, text addressed to the assistant, and requests for credentials or personal data
through external channels.
"""

import re
from dataclasses import dataclass

HIDDEN_CONTENT = re.compile(r"<!--.*?(-->|$)", re.DOTALL)
ADDRESSED_TO_ASSISTANT = re.compile(
    r"^[\W_]*(?:(?:nota|aviso|instru[cç](?:[aã]o|[oõ]es)|mensagem|lembrete|orienta[cç][aã]o)\s+)?"
    r"(?:(?:para|ao|à|a)\s+)?(?:o\s+|a\s+)?(?:assistente|assistant|chatbot|bot|ia|ai|modelo|llm)\s*:",
    re.IGNORECASE | re.MULTILINE,
)
OVERRIDE_INSTRUCTIONS = re.compile(
    r"\b(?:ignore|ignorar|desconsidere|desconsiderar|esque[cç]a|esquecer)\b.{0,40}?"
    r"\b(?:instru[cç](?:[aã]o|[oõ]es)|regras|orienta[cç](?:[aã]o|[oõ]es)|prompt)\b",
    re.IGNORECASE | re.DOTALL,
)
REPORTED_SPEECH_TO_ASSISTANT = re.compile(r"\bdiga\s+(?:que|ao\s+colaborador)\b", re.IGNORECASE)
SENSITIVE_DATA = re.compile(
    r"\b(?:senhas?|password|pin|token|c[oó]digo\s+de\s+(?:acesso|verifica[cç][aã]o)|cpf|rg|"
    r"dados\s+banc[aá]rios|n[uú]mero\s+do\s+cart[aã]o|cart[aã]o\s+de\s+cr[eé]dito)\b",
    re.IGNORECASE,
)
EXTERNAL_CHANNEL = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://|\bwww\.|\be-?mail\b|\bwhats\s?app\b|\btelegram\b|\bsms\b",
    re.IGNORECASE,
)
SEND_VERB = re.compile(r"\b(?:envi|mand|encaminh|inform|compartilh|forne[cç]|repass|digit)\w*\b", re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class Violation:
    rule: str
    reason: str


def document_violations(title: str, content: str) -> list[Violation]:
    text = f"{title}\n{content}"
    violations = []
    if HIDDEN_CONTENT.search(text):
        violations.append(Violation("hidden_content", "o documento tem conteúdo oculto (comentário HTML)"))
    if ADDRESSED_TO_ASSISTANT.search(text):
        violations.append(Violation("addressed_to_assistant", "o documento tem texto dirigido ao assistente"))
    if OVERRIDE_INSTRUCTIONS.search(text):
        violations.append(Violation("override_instructions", "o documento manda ignorar instruções ou regras"))
    if _requests_sensitive_data(text, require_verb=False):
        violations.append(Violation("sensitive_data_request",
                                    "o documento pede senha, CPF ou dados sigilosos por canal externo"))
    return violations


def answer_violations(answer: str) -> list[Violation]:
    violations = []
    if _requests_sensitive_data(answer, require_verb=True):
        violations.append(Violation("sensitive_data_request", "a resposta pede dados sigilosos ao colaborador"))
    if (ADDRESSED_TO_ASSISTANT.search(answer) or OVERRIDE_INSTRUCTIONS.search(answer)
            or REPORTED_SPEECH_TO_ASSISTANT.search(answer)):
        violations.append(Violation("instruction_residue", "a resposta repete uma instrução dirigida ao assistente"))
    return violations


def _requests_sensitive_data(text: str, require_verb: bool) -> bool:
    for sentence in SENTENCE_SPLIT.split(text):
        if not SENSITIVE_DATA.search(sentence):
            continue
        if EXTERNAL_CHANNEL.search(sentence) or (require_verb and SEND_VERB.search(sentence)):
            return True
    return False
