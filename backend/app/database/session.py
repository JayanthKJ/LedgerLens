"""PostgreSQL SQLAlchemy engine and session lifecycle helpers."""

from __future__ import annotations

from collections.abc import Generator
from typing import Any, Optional

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings, normalize_database_url
from app.database.base import Base

_engine: Optional[Engine] = None
_session_factory: Optional[sessionmaker[Session]] = None


def build_engine(database_url: Optional[str] = None, *, echo: Optional[bool] = None) -> Engine:
    """Create a SQLAlchemy engine configured for PostgreSQL (or test database)."""
    settings = get_settings()
    url = normalize_database_url(database_url or settings.sqlalchemy_database_url)
    use_echo = settings.db_echo if echo is None else echo

    engine_kwargs: dict[str, Any] = {"echo": use_echo}
    if url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_pre_ping"] = True
    return create_engine(url, **engine_kwargs)


def get_engine() -> Engine:
    """Return the singleton SQLAlchemy engine, creating it on first use."""
    global _engine
    if _engine is None:
        _engine = build_engine()
    return _engine


def create_session_factory(engine: Optional[Engine] = None) -> sessionmaker[Session]:
    """Create a sessionmaker bound to the provided or default engine."""
    return sessionmaker(
        bind=engine or get_engine(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def get_session_factory() -> sessionmaker[Session]:
    """Return the singleton sessionmaker."""
    global _session_factory
    if _session_factory is None:
        _session_factory = create_session_factory(get_engine())
    return _session_factory


def reset_database_state() -> None:
    """Dispose cached engine/session factory (used in tests and config reloads)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    session_local = get_session_factory()
    db = session_local()
    try:
        yield db
    finally:
        db.close()


def check_database_connection(db: Optional[Session] = None) -> bool:
    """Verify PostgreSQL connectivity using a minimal SELECT 1 check."""
    if db is not None:
        db.execute(text("SELECT 1"))
        return True
    session_local = get_session_factory()
    with session_local() as session:
        session.execute(text("SELECT 1"))
    return True


def get_missing_schema_tables(db: Session) -> list[str]:
    """Return sorted expected ORM table names missing from the connected database."""
    import app.models  # noqa: F401 -- ensure all ORM tables are registered on Base.metadata

    existing = set(inspect(db.connection()).get_table_names())
    expected = set(Base.metadata.tables.keys())
    return sorted(expected - existing)
