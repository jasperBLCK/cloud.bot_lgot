"""Суточные счётчики карты спроса

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'demand_counters',
        sa.Column('day', sa.String(length=10), nullable=False),
        sa.Column('metric', sa.String(length=20), nullable=False),
        sa.Column('key', sa.String(length=120), nullable=False),
        sa.Column('detail', sa.String(length=40), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('day', 'metric', 'key', 'detail'),
    )


def downgrade() -> None:
    op.drop_table('demand_counters')
