"""Пункты статей в привязках начальных карточек

Revision ID: 0004
Revises: 0003

Цитата в выдаче берётся из пункта, указанного в привязке. В базах, заполненных до появления
поля `clause`, начальные карточки остались без него — дописываем пункт там, где его ещё нет.
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

CLAUSES = {
    ("fed-housing-right", "159-FZ", "8"): "1",
    ("fed-social-stipend", "159-FZ", "6"): "3",
    ("fed-study-materials", "159-FZ", "6"): "4",
    ("fed-study-leave", "159-FZ", "6"): "8",
    ("fed-second-vocational", "159-FZ", "6"): "2",
    ("fed-unemployment-benefit", "565-FZ", "47"): "3",
    ("fed-unemployment-benefit", "159-FZ", "9"): "1",
    ("fed-housing-payment", "159-FZ", "8.1"): "1",
    ("fed-graduation-allowance", "159-FZ", "6"): "7",
    ("fed-free-legal-aid", "324-FZ", "20"): "1",
}

measures = sa.table("measures", sa.column("id", sa.String), sa.column("version", sa.Integer),
                    sa.column("payload", sa.JSON))


def _rewrite(change) -> None:
    conn = op.get_bind()
    for card_id in sorted({card_id for card_id, _, _ in CLAUSES}):
        for _ in range(5):  # карточку могли править, пока шла миграция: перечитываем и повторяем
            row = conn.execute(sa.select(measures.c.version, measures.c.payload)
                               .where(measures.c.id == card_id)).first()
            if not row:
                break
            refs = [dict(r) for r in row.payload.get("legal_refs", [])]
            changed = False
            for ref in refs:
                clause = CLAUSES.get((card_id, ref.get("act_id"), ref.get("article")))
                changed = change(ref, clause) or changed
            if not changed:
                break
            done = conn.execute(sa.update(measures)
                                .where(measures.c.id == card_id, measures.c.version == row.version)
                                .values(payload={**row.payload, "legal_refs": refs}))
            if done.rowcount == 1:
                break


def upgrade() -> None:
    def add(ref, clause):
        if clause and not ref.get("clause"):
            ref["clause"] = clause
            return True
        return False
    _rewrite(add)


def downgrade() -> None:
    def drop(ref, clause):
        if clause and ref.get("clause") == clause:
            ref["clause"] = None
            return True
        return False
    _rewrite(drop)
