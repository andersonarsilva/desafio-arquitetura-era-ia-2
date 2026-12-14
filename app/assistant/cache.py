"""Cache de respostas: exato e semântico (pgvector), no escopo de uma empresa e de uma versão da base (ADR-0001, ADR-0002)."""

import hashlib
import re

from psycopg.types.json import Jsonb

from . import config, db
from .telemetry import tracer


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(tenant_id: str, generation: int, question: str) -> str:
    return hashlib.sha256(f"{tenant_id}\x1f{generation}\x1f{normalize(question)}".encode()).hexdigest()


def get_exact(tenant_id: str, generation: int, question: str) -> dict | None:
    with tracer.start_as_current_span("cache.exact.lookup") as span, db.connect() as conn:
        row = conn.execute("SELECT response FROM answer_cache WHERE cache_key = %s",
                           (exact_key(tenant_id, generation, question),)).fetchone()
        span.set_attribute("app.cache.hit", row is not None)
    return row[0] if row else None


def put_exact(tenant_id: str, generation: int, question: str, response: dict) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO answer_cache (cache_key, tenant_id, kb_generation, question, response) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (cache_key) DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (exact_key(tenant_id, generation, question), tenant_id, generation, question, Jsonb(response)),
        )


def get_semantic(tenant_id: str, generation: int, embedding: list[float]) -> tuple[dict, float] | None:
    with tracer.start_as_current_span("cache.semantic.lookup") as span:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
                "WHERE tenant_id = %s AND kb_generation = %s ORDER BY embedding <=> %s::vector LIMIT 1",
                (db.vector_literal(embedding), tenant_id, generation, db.vector_literal(embedding)),
            ).fetchone()
        hit = bool(row and row[1] >= config.SEMANTIC_CACHE_THRESHOLD)
        span.set_attribute("app.cache.hit", hit)
        if row:
            span.set_attribute("app.semantic_similarity", float(row[1]))
    return (row[0], float(row[1])) if hit else None


def put_semantic(tenant_id: str, generation: int, question: str, embedding: list[float], response: dict) -> None:
    with db.connect() as conn:
        conn.execute("INSERT INTO semantic_cache (tenant_id, kb_generation, question, embedding, response) "
                     "VALUES (%s, %s, %s, %s::vector, %s)",
                     (tenant_id, generation, question, db.vector_literal(embedding), Jsonb(response)))


def purge_before(conn, tenant_id: str, generation: int) -> None:
    """Drops answers derived from older versions of the tenant's knowledge base."""
    for table in ("answer_cache", "semantic_cache"):
        conn.execute(f"DELETE FROM {table} WHERE tenant_id = %s AND kb_generation < %s", (tenant_id, generation))
