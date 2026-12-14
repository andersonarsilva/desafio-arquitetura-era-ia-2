import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

EDGE_URL = os.environ.get("EVAL_EDGE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("EVAL_PROVIDER_URL", "http://localhost:8090")
HR_URL = os.environ.get("EVAL_HR_URL", "http://localhost:8091")
JAEGER_URL = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686")
TIMEOUT_SECONDS = float(os.environ.get("EVAL_HTTP_TIMEOUT", "30"))


class EvaluatorError(Exception):
    """The evaluator could not execute: a broken evaluator never counts as a pass."""


@dataclass(frozen=True)
class Response:
    status: int
    body: object
    text: str


def request(method: str, url: str, payload: object | None = None, token: str | None = None) -> Response:
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
            return _build(resp.status, resp.read())
    except urllib.error.HTTPError as exc:
        return _build(exc.code, exc.read())
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise EvaluatorError(f"{method} {url} inacessível: {exc}") from exc


def _build(status: int, raw: bytes) -> Response:
    text = raw.decode("utf-8", errors="replace")
    try:
        body: object = json.loads(text) if text else None
    except ValueError:
        body = None
    return Response(status=status, body=body, text=text)


def expect_status(response: Response, accepted: list[int], what: str) -> Response:
    if response.status not in accepted:
        raise EvaluatorError(f"{what}: HTTP {response.status} (esperado {accepted}): {response.text[:200]}")
    return response
