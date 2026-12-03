"""Run bounded integration suites against this GitHub job's temporary PG service.

This script refuses normal local execution. It does not accept a DB URL,
credentials, database name, or test arguments from the owner's environment.
Each suite uses a fresh CI database so test fixtures cannot contaminate others.
The Actions service is disposed by the runner; no existing DB is dropped.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import psycopg
from psycopg import sql


ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "quota": ["backend/tests/backend/test_m18_fix_quota_postgres.py"],
    "business": ["backend/tests/backend/test_postgres_persistence.py"],
    "retrieval": [
        "backend/tests/rag/test_managed_policy.py",
        "backend/tests/rag/test_pgvector_integration.py",
    ],
    "fulltext": ["backend/tests/rag/test_fulltext_integration.py"],
}


def main():
    if os.getenv("GITHUB_ACTIONS") != "true":
        raise SystemExit("Only the disposable GitHub Actions job may run this script.")
    port = os.environ["RESOLVEAI_CI_PG_PORT"]
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise SystemExit("Invalid CI PostgreSQL service port.")
    safe_names = {
        "PATH", "HOME", "USER", "LANG", "LC_ALL", "TMPDIR", "TMP", "TEMP",
        "SYSTEMROOT", "WINDIR", "VIRTUAL_ENV",
    }
    clean_env = {key: value for key, value in os.environ.items() if key.upper() in safe_names}
    clean_env.update({
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "RESOLVEAI_ENVIRONMENT": "local",
        "RESOLVEAI_EXTERNAL_INFERENCE_ENABLED": "false",
        "RESOLVEAI_EVALUATION_ENABLED": "false",
        "RESOLVEAI_MODEL_DISCOVERY_ENABLED": "false",
        "RESOLVEAI_ZERO_COST_MODE": "true",
    })
    if (ROOT / ".env").exists():
        raise SystemExit("Refusing CI database tests in a worktree containing .env.")
    for name, tests in SUITES.items():
        db = f"resolveai_ci_{name}"
        with psycopg.connect(
            host="127.0.0.1", port=int(port), dbname="postgres",
            user="resolveai_ci", password="synthetic_ci_only",
            autocommit=True, connect_timeout=10,
        ) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db)))
        url = f"postgresql+psycopg://resolveai_ci:synthetic_ci_only@127.0.0.1:{port}/{db}"
        print(f"=== Fresh disposable PostgreSQL suite: {name} ===", flush=True)
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "backend", env={**clean_env, "RESOLVEAI_DATABASE_URL": url},
            check=True,
        )
        subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-rs", *tests],
            cwd=ROOT, env={**clean_env, "RESOLVEAI_TEST_POSTGRES_URL": url},
            check=True,
        )


if __name__ == "__main__":
    main()
