"""Read-only, offline PG/vector evaluation of all public suites and a frozen validation extension."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from .corpus import POLICY_CORPUS
from .fresh_validation_v1 import QUESTIONS, run as run_fresh
from .quality_gate import _suites
from .query_normalization_experiment import compare, NormalizedRetriever

DATABASE = "resolveai_phase04_benchmark"
FIELDS = ("document_id", "document_version", "section", "release_id",
          "status", "visibility", "text")

def validate_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in {"postgresql", "postgresql+psycopg", "postgresql+psycopg2"}
        or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
        or parsed.path != "/" + DATABASE or parsed.query or parsed.fragment
        or any(os.environ.get(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGOPTIONS"))):
        raise ValueError("requires dedicated loopback benchmark database without connection overrides")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("invalid port")

def model_digest(directory):
    directory = Path(directory).resolve(strict=True)
    if not directory.is_dir() or not (directory / "config.json").is_file() or not any(
        (directory / p).is_file() for p in ("model.safetensors", "pytorch_model.bin")
    ):
        raise ValueError("provide a cached model snapshot containing config and weights")
    digest = hashlib.sha256()
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(directory).as_posix().encode() + b"\0")
            file_hash = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    file_hash.update(chunk)
            digest.update(file_hash.digest())
    return digest.hexdigest()

def verify_rows(rows, vectors):
    expected = {tuple(getattr(r, k) for k in FIELDS): v for r, v in zip(POLICY_CORPUS, vectors)}
    if len(vectors) != len(POLICY_CORPUS) or len(rows) != len(expected):
        raise ValueError("benchmark corpus row count differs")
    seen = set()
    for row in rows:
        key = tuple(getattr(row, k) for k in FIELDS)
        if row.version_id is not None or key not in expected or key in seen:
            raise ValueError("unexpected, duplicate, or managed policy row")
        seen.add(key)
        actual, wanted = row.embedding, expected[key]
        if len(actual) != 384 or len(wanted) != 384 or not all(
            math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-4, abs_tol=1e-5)
            for a, b in zip(actual, wanted)
        ):
            raise ValueError("stored vector differs from provided cached model")

def checked_answer(retriever):
    from backend.app.ai.answer import answer_from_published_policy
    def answer(query, audience):
        result = answer_from_published_policy(query, audience=audience, policy_retriever=retriever)
        if result.retrieval_mode == "semantic_unavailable":
            raise RuntimeError("semantic retrieval unavailable; benchmark invalid")
        return result
    return answer

def latency(retriever):
    answer = checked_answer(retriever)
    cases = [c for _, suite, _ in _suites() for c in suite] + [q.case for q in QUESTIONS]
    def execute(c):
        return answer(c.query, c.audience)
    execute(cases[0])
    samples = []
    for case in cases:
        start = time.perf_counter()
        execute(case)
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return {"samples": len(samples), "p50_ms": samples[math.ceil(.50*len(samples))-1],
            "p95_ms": samples[math.ceil(.95*len(samples))-1],
            "scope": "warm sequential policy answer path; not HTTP or hosted latency"}

def run(database_url, model_dir, cross_encoder_dir=None):
    validate_url(database_url)
    fingerprint = model_digest(model_dir)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from sqlalchemy import event, select, text
    from sqlalchemy.orm import Session
    from sqlalchemy.engine import make_url
    from .pgvector_store import PgVectorPolicyRetriever, PolicyEmbeddingRow
    from .semantic import SentenceTransformerEmbeddingProvider
    parsed = make_url(database_url)
    if parsed.host not in {"localhost", "127.0.0.1", "::1"} or parsed.database != DATABASE or parsed.query:
        raise ValueError("SQLAlchemy connection target does not match benchmark database")
    model = SentenceTransformerEmbeddingProvider(model_name=str(Path(model_dir).resolve()), local_files_only=True)
    vectors = model.embed([f"{r.section}\n{r.text}" for r in POLICY_CORPUS])
    retriever = PgVectorPolicyRetriever(database_url, model, managed_only=False)
    engine = retriever._engine

    @event.listens_for(engine, "begin")
    def readonly(connection):
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        database, address = connection.execute(text("SELECT current_database(), host(inet_server_addr())")).one()
        if database != DATABASE or address not in {"127.0.0.1", "::1"}:
            raise ValueError("database identity does not match dedicated local benchmark")

    def verify():
        with Session(engine) as session:
            verify_rows(session.scalars(select(PolicyEmbeddingRow)).all(), vectors)

    try:
        verify()
        report = compare(retriever, answer_factory=checked_answer)
        normalized = NormalizedRetriever(retriever)
        report["fresh_validation"] = {"baseline": run_fresh(retriever, answer_fn=checked_answer(retriever)),
                                      "candidate": run_fresh(normalized, answer_fn=checked_answer(normalized))}
        from .clause_quality_experiment import compare_clauses
        report["clause_experiments"] = compare_clauses(retriever, model)
        from .clause_calibration import calibrate
        report["clause_calibration"] = calibrate(retriever, model)
        if cross_encoder_dir is not None:
            from .cross_encoder_experiment import LocalCrossEncoder, compare_cross_encoder
            cross_encoder_dir = Path(cross_encoder_dir).resolve()
            if not (cross_encoder_dir / "model.safetensors").is_file():
                raise ValueError("cross encoder requires local safetensors weights")
            cross_digest = model_digest(cross_encoder_dir)
            report["cross_encoder"] = compare_cross_encoder(retriever, model, LocalCrossEncoder(cross_encoder_dir))
            if model_digest(cross_encoder_dir) != cross_digest:
                raise ValueError("cross-encoder files changed during run")
            report["cross_encoder"]["model_sha256"] = cross_digest
        report["latency"] = {"baseline": latency(retriever), "candidate": latency(normalized)}
        verify()
        if model_digest(model_dir) != fingerprint:
            raise ValueError("cached model files changed during run")
        report.update(model_sha256=fingerprint, corpus_rows=len(POLICY_CORPUS),
                      total_questions=190, database_scope="verified synthetic loopback corpus; read only",
                      release_approval=False,
                      caveat="Public fixture only. Keep database/model isolated for the entire run. No independent holdout or hosted runtime evidence.")
        return report
    finally:
        retriever.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--cross-encoder-dir", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    url = os.environ.get("RESOLVEAI_DATABASE_URL")
    if not url:
        parser.error("RESOLVEAI_DATABASE_URL is required")
    payload = run(url, args.model_dir, args.cross_encoder_dir)
    args.output.write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Wrote full public evaluation report; not a release approval.")

if __name__ == "__main__":
    main()
