"""Database setup. SQLite for the prototype; any SQLAlchemy URL (e.g. PostgreSQL) works via OMNIS_DATABASE_URL."""
from __future__ import annotations

import threading
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from . import config

SCHEMA_VERSION = 2

_is_sqlite = config.DATABASE_URL.startswith("sqlite")
engine = create_engine(
    config.DATABASE_URL,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    pool_pre_ping=not _is_sqlite,
    future=True,
)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - driver hook
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
_init_lock = threading.Lock()
_db_initialized = False


class Base(DeclarativeBase):
    pass


def ensure_db() -> None:
    """Idempotently initialize the database once per process (safe for serverless cold starts)."""
    global _db_initialized
    if _db_initialized:
        return
    with _init_lock:
        if _db_initialized:
            return
        init_db()
        _db_initialized = True


def get_db() -> Iterator[Session]:
    ensure_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_add_columns() -> list[str]:
    """Idempotent lightweight migration: add any model column missing from an existing table
    (older databases keep working). Returns the DDL statements that were applied."""
    from sqlalchemy import JSON, Boolean, DateTime, Float, Integer, LargeBinary, inspect

    insp = inspect(engine)
    applied = []
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                ddl = f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}'
                default = col.default.arg if (col.default is not None and getattr(col.default, "is_scalar", False)) else None
                if default is None and not col.nullable:
                    t = col.type
                    default = False if isinstance(t, Boolean) else 0 if isinstance(t, (Integer, Float)) else "{}" if isinstance(t, JSON) else None if isinstance(t, (DateTime, LargeBinary)) else ""
                if isinstance(default, bool):
                    ddl += f" DEFAULT {1 if default else 0}"
                elif isinstance(default, (int, float)):
                    ddl += f" DEFAULT {default}"
                elif isinstance(default, str):
                    ddl += " DEFAULT '" + default.replace("'", "''") + "'"
                conn.execute(text(ddl))
                applied.append(ddl)
    return applied


def init_db() -> None:
    """Schema initialisation with a version marker and an idempotent add-column migration.
    For PostgreSQL deployments use Alembic (see docs/ARCHITECTURE.md); the models are portable."""
    global _db_initialized
    from . import models  # noqa: F401  (register models)

    Base.metadata.create_all(bind=engine)
    _migrate_add_columns()
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_meta (key VARCHAR PRIMARY KEY, value VARCHAR)"))
        row = conn.execute(text("SELECT value FROM schema_meta WHERE key='schema_version'")).fetchone()
        if row is None:
            conn.execute(text("INSERT INTO schema_meta (key, value) VALUES ('schema_version', :v)"), {"v": str(SCHEMA_VERSION)})
        else:
            conn.execute(text("UPDATE schema_meta SET value=:v WHERE key='schema_version'"), {"v": str(SCHEMA_VERSION)})
    from .seed import seed_accounts
    seed_accounts()
    _db_initialized = True


def reset_db() -> None:
    global _db_initialized
    from . import models  # noqa: F401

    _db_initialized = False
    Base.metadata.drop_all(bind=engine)
    init_db()
