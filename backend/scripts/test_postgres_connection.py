"""Read-only PostgreSQL connectivity smoke test for LedgerLens.

Reads DATABASE_URL from the environment (or root `.env`), connects using the
project's PostgreSQL driver (`psycopg`, with `psycopg2` fallback if present),
and runs `SELECT version(), current_database(), current_user;`.

Does NOT create tables, modify data, or print credentials.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlparse

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


_CREDENTIAL_URL_RE = re.compile(r"(postgres(?:ql)?(?:\+\w+)?://)([^:@/\s]+):([^@/\s]+)@")


def _redact_secrets(text: str) -> str:
    return _CREDENTIAL_URL_RE.sub(r"\1***:***@", text)


def _normalize_driver_dsn(database_url: str) -> str:
    if database_url.startswith("postgresql+psycopg://"):
        return "postgresql://" + database_url[len("postgresql+psycopg://") :]
    if database_url.startswith("postgresql+psycopg2://"):
        return "postgresql://" + database_url[len("postgresql+psycopg2://") :]
    if database_url.startswith("postgres://"):
        return "postgresql://" + database_url[len("postgres://") :]
    return database_url


def _classify_pg_error(exc: Exception) -> tuple[str, str]:
    sqlstate = getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)
    raw_msg = _redact_secrets(str(exc)).strip()
    upper = raw_msg.upper()

    if sqlstate in {"28P01", "28000"} or "PASSWORD AUTHENTICATION FAILED" in upper or "AUTHENTICATION" in upper:
        return "Authentication failure", "Verify the PostgreSQL username and password in DATABASE_URL."
    if sqlstate == "3D000" or ("DATABASE" in upper and "DOES NOT EXIST" in upper):
        return "Database not found", "Verify the target database name exists on the PostgreSQL server."
    if "SSL" in upper or "TLS" in upper or "CERTIFICATE" in upper or "PG_HBA" in upper:
        return "TLS/SSL connection failure", "Check sslmode/TLS configuration and server pg_hba.conf rules."
    if any(
        tok in upper
        for tok in (
            "CONNECTION REFUSED",
            "TIMEOUT",
            "TIMED OUT",
            "COULD NOT TRANSLATE HOST",
            "NAME OR SERVICE NOT KNOWN",
            "NO SUCH HOST",
            "NETWORK IS UNREACHABLE",
            "CONNECTION TO SERVER",
        )
    ):
        return "Host/network failure", "Verify PostgreSQL host, port, firewall, and that the server is running."
    return "Connection error", raw_msg or exc.__class__.__name__


def _connect_and_query(dsn: str):
    start = time.perf_counter()
    try:
        import psycopg  # type: ignore

        with psycopg.connect(dsn, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version(), current_database(), current_user;")
                row = cur.fetchone()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return "psycopg", row, elapsed_ms
    except ModuleNotFoundError:
        import psycopg2  # type: ignore

        conn = psycopg2.connect(dsn, connect_timeout=5)
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT version(), current_database(), current_user;")
                    row = cur.fetchone()
        finally:
            conn.close()
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return "psycopg2", row, elapsed_ms


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    if load_dotenv is not None:
        load_dotenv(repo_root / ".env", override=False)

    raw_url = (os.getenv("DATABASE_URL") or "").strip()
    if not raw_url:
        print("PostgreSQL smoke test: PENDING / NOT CONFIGURED")
        print("Reason: Missing configuration — DATABASE_URL environment variable is not set.")
        return 2

    parsed = urlparse(_normalize_driver_dsn(raw_url))
    if parsed.username == "user" and parsed.password == "password":
        print("PostgreSQL smoke test: PENDING / PLACEHOLDER CONFIG")
        print("Reason: DATABASE_URL still contains placeholder credentials (user:password).")
        return 2

    dsn = _normalize_driver_dsn(raw_url)
    safe_target = f"{parsed.hostname or 'localhost'}:{parsed.port or 5432}/{parsed.path.lstrip('/') or '<default>'}"
    print(f"Testing PostgreSQL connection to {safe_target} ...")

    try:
        driver_name, row, elapsed_ms = _connect_and_query(dsn)
    except ModuleNotFoundError:
        print("PostgreSQL smoke test: FAILED")
        print("Category: Missing driver — install dependencies from backend/requirements.txt (`psycopg[binary]`).")
        return 1
    except Exception as exc:
        category, detail = _classify_pg_error(exc)
        print("PostgreSQL smoke test: FAILED")
        print(f"Category: {category}")
        print(f"Detail: {_redact_secrets(detail)}")
        return 1

    pg_version, db_name, db_user = row if row else ("unknown", "unknown", "unknown")
    print("PostgreSQL smoke test: PASSED")
    print(f"Driver: {driver_name}")
    print(f"PostgreSQL version: {pg_version}")
    print(f"Database name: {db_name}")
    print(f"Current user: {db_user}")
    print(f"Connection latency: {elapsed_ms:.1f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
