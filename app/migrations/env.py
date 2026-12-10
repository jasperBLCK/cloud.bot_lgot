"""Окружение Alembic. Соединение передаёт приложение (app.db.upgrade) либо берётся из DATABASE_URL."""
from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine

from app.config import load_settings
from app.db import metadata


def _run(connection) -> None:
    context.configure(connection=connection, target_metadata=metadata, render_as_batch=connection.dialect.name == "sqlite")
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    with create_engine(load_settings().database_url).connect() as conn:
        _run(conn)
        conn.commit()
