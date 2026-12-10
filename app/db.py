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

event_counters = Table(
    "event_counters",
    metadata,
    Column("day", String(10), primary_key=True),
    Column("event", String(40), primary_key=True),
    Column("card_id", String(120), primary_key=True, default=""),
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
        engine = create_engine(database_url, **kwargs)
    else:
        engine = create_engine(database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)
    metadata.create_all(engine)
    return engine
