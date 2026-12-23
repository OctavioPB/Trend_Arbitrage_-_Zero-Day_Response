"""Detector decision log (R2, R3).

Revision ID: 012
Revises: 011
Create Date: 2026-12-22

One row per cluster, detector and 5-minute bucket, including clusters that did not
alert. This is what makes recall measurable and shadow mode possible.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "012"
down_revision: Union[str, None] = "011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TS = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    op.create_table(
        "detector_decisions",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("decided_at", _TS, nullable=False),
        sa.Column("bucket", _TS, nullable=False),
        sa.Column("topic_cluster", sa.Text(), nullable=False),
        sa.Column("detector", sa.Text(), nullable=False),
        sa.Column("detector_version", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("alerted", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("bucket", "topic_cluster", "detector", name="uq_dd_bucket"),
    )
    op.create_index("ix_dd_decided_at", "detector_decisions", ["decided_at"])


def downgrade() -> None:
    op.drop_table("detector_decisions")
