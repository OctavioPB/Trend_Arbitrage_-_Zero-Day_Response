"""Human labels and calibrated confidence (R2, R7).

Revision ID: 011
Revises: 010
Create Date: 2026-12-22

A label is a person's decision. A model suggestion is stored beside it, never as it.
blind = the person had not seen the suggestion.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "011"
down_revision: Union[str, None] = "010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TS = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    op.create_table(
        "signal_labels",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=False),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column(
            "event_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("enriched_signals.event_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("labeler", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("suggested_category", sa.Text()),
        sa.Column("suggested_by", sa.Text()),
        sa.Column("blind", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", _TS, server_default=sa.text("NOW()"), nullable=False),
        sa.UniqueConstraint("event_id", "labeler", name="uq_sl_event_labeler"),
        sa.CheckConstraint("category IN ('opportunity', 'threat', 'noise')", name="ck_sl_category"),
    )
    op.add_column("enriched_signals", sa.Column("calibrated_confidence", sa.Numeric(4, 3)))


def downgrade() -> None:
    op.drop_column("enriched_signals", "calibrated_confidence")
    op.drop_table("signal_labels")
