"""Semantic topic clusters (R4).

Revision ID: 013
Revises: 012
Create Date: 2026-12-22

key is permanent and is what every other table stores. display_name can change
without resetting a cluster's baseline.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "013"
down_revision: Union[str, None] = "012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TS = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    op.create_table(
        "topic_clusters",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("embedding_model", sa.Text(), nullable=False),
        sa.Column("centroid", postgresql.ARRAY(sa.REAL()), nullable=False),
        sa.Column("signal_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("merged_into", sa.Text(), sa.ForeignKey("topic_clusters.key")),
        sa.Column("first_seen", _TS, server_default=sa.text("NOW()"), nullable=False),
        sa.Column("last_seen", _TS, server_default=sa.text("NOW()"), nullable=False),
    )
    op.create_index("ix_tc_last_seen", "topic_clusters", ["last_seen"])


def downgrade() -> None:
    op.drop_table("topic_clusters")
