from __future__ import annotations

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
)
from sqlalchemy.engine import Engine
from sqlalchemy.pool import StaticPool

metadata = MetaData()

measures = Table(
    "measures",
    metadata,
    Column("id", String(120), primary_key=True),
    Column("status", String(20), nullable=False),
    Column("version", Integer, nullable=False),
    Column("payload", JSON, nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

measure_revisions = Table(
    "measure_revisions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("measure_id", String(120), nullable=False),
    Column("version", Integer, nullable=False),
    Column("saved_at", DateTime(timezone=True), nullable=False),
    Column("editor", String(200), nullable=False),
    Column("note", String(400), nullable=False),
    Column("snapshot", JSON, nullable=False),
    Index("ix_revisions_measure_version", "measure_id", "version", unique=True),
)

audit_log = Table(
    "audit_log",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("actor", String(100), nullable=False),
    Column("action", String(60), nullable=False),
    Column("measure_id", String(120)),
    Column("details", JSON),
)

staff = Table(
    "staff",
    metadata,
    Column("login", String(40), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("role", String(20), nullable=False),
    Column("token_sha256", String(64), nullable=False, unique=True),
    Column("active", Boolean, nullable=False, default=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True)),
)

event_counters = Table(
    "event_counters",
    metadata,
    Column("day", String(10), primary_key=True),
    Column("event", String(40), primary_key=True),
    Column("card_id", String(120), primary_key=True, default=""),
    Column("count", Integer, nullable=False, default=0),
)

# Карта спроса: только суточные счётчики с ключами из закрытых словарей (см. app/demand.py).
demand_counters = Table(
    "demand_counters",
    metadata,
    Column("day", String(10), primary_key=True),
    Column("metric", String(20), primary_key=True),
    Column("key", String(120), primary_key=True),
    Column("detail", String(40), primary_key=True, default=""),
    Column("count", Integer, nullable=False, default=0),
)

error_reports = Table(
    "error_reports",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("card_id", String(120), nullable=False),
    Column("reason", String(40), nullable=False),
    Column("comment", String(400), nullable=False, default=""),
    Column("resolved", Boolean, nullable=False, default=False),
)

legal_articles = Table(
    "legal_articles",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("act_id", String(40), nullable=False),
    Column("article", String(20), nullable=False),
    Column("edition", String(10)),
    Column("fingerprint", String(64), nullable=False),
    Column("text", Text, nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Index("ix_legal_articles_act_article", "act_id", "article"),
)

legal_sync_runs = Table(
    "legal_sync_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("ok", Boolean, nullable=False),
    Column("summary", JSON, nullable=False),
)


def make_engine(database_url: str) -> Engine:
    if database_url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if database_url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool
        engine = create_engine(database_url, hide_parameters=True, **kwargs)
    else:
        engine = create_engine(database_url, hide_parameters=True, pool_pre_ping=True, pool_size=5, max_overflow=5)
    upgrade(engine)
    return engine


BASELINE_REVISION = "0001"
_MIGRATIONS_LOCK = 67_089  # произвольный ключ advisory-блокировки PostgreSQL


def upgrade(engine: Engine) -> None:
    """Доводит схему до последней миграции. Безопасно при одновременном старте нескольких реплик."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect, text

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).resolve().parent / "migrations"))
    with engine.connect() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": _MIGRATIONS_LOCK})
        try:
            cfg.attributes["connection"] = conn
            tables = set(inspect(conn).get_table_names())
            # База, созданная до появления миграций: схема уже соответствует первой ревизии.
            if "measures" in tables and "alembic_version" not in tables:
                command.stamp(cfg, BASELINE_REVISION)
            command.upgrade(cfg, "head")
            conn.commit()
        finally:
            if conn.dialect.name == "postgresql":
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": _MIGRATIONS_LOCK})
                conn.commit()
