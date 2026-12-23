"""Near-duplicate tracking and market saturation (R5, R6).

Revision ID: 014
Revises: 013
Create Date: 2026-12-22

duplicate_of points at the first copy of a text. Copies are kept, but count as one
piece of evidence.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "014"
down_revision: Union[str, None] = "013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TS = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    op.add_column("enriched_signals", sa.Column("minhash", postgresql.ARRAY(sa.BigInteger())))
    op.add_column("enriched_signals", sa.Column("duplicate_of", postgresql.UUID(as_uuid=False)))
    op.create_table(
        "saturation_snapshots",
        sa.Column("topic_cluster", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("measured_at", _TS, server_default=sa.text("NOW()"), nullable=False),
        sa.Column("saturation", sa.Float()),
        sa.Column("details", postgresql.JSONB()),
        sa.PrimaryKeyConstraint("topic_cluster", "source", "measured_at", name="pk_ss"),
    )


def downgrade() -> None:
    op.drop_table("saturation_snapshots")
    op.drop_column("enriched_signals", "duplicate_of")
    op.drop_column("enriched_signals", "minhash")
