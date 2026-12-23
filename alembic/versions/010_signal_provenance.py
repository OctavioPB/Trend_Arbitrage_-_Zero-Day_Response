"""Signal provenance, classification status and Golden Record evidence (R0).

Revision ID: 010
Revises: 009
Create Date: 2026-12-22

- author was queried by the predictive layer but never existed.
- published_at separates when a post was written from when we collected it.
- classification_status stops LLM failures from being recorded as noise.
- topic_cluster is the stable grouping key, backfilled from the first tag.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "010"
down_revision: Union[str, None] = "009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TS = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    t = "enriched_signals"
    op.add_column(t, sa.Column("author", sa.Text()))
    op.add_column(t, sa.Column("published_at", _TS))
    op.add_column(
        t,
        sa.Column("classification_status", sa.Text(), server_default="ok", nullable=False),
    )
    op.add_column(
        t, sa.Column("classification_attempts", sa.Integer(), server_default="1", nullable=False)
    )
    op.add_column(t, sa.Column("classifier_model", sa.Text()))
    op.add_column(t, sa.Column("topic_cluster", sa.Text()))
    op.add_column(t, sa.Column("sentiment_target", sa.Text()))
    op.add_column(t, sa.Column("intent_stage", sa.Text()))
    op.create_check_constraint(
        "ck_es_classification_status", t, "classification_status IN ('ok', 'failed')"
    )
    op.execute(
        r"""
        UPDATE enriched_signals
        SET topic_cluster = regexp_replace(lower(trim(topic_tags[1])), '[\s_/-]+', '-', 'g')
        WHERE array_length(topic_tags, 1) > 0
        """
    )
    op.create_index("ix_es_cluster_collected", t, ["topic_cluster", "collected_at"])
    op.create_index(
        "ix_es_failed",
        t,
        ["collected_at"],
        postgresql_where=sa.text("classification_status = 'failed'"),
    )

    g = "golden_records"
    op.add_column(g, sa.Column("evidence", postgresql.JSONB()))
    op.add_column(g, sa.Column("display_name", sa.Text()))
    op.add_column(
        g,
        sa.Column("verification_status", sa.Text(), server_default="unverified", nullable=False),
    )
    op.create_check_constraint(
        "ck_gr_verification_status",
        g,
        "verification_status IN ('unverified', 'verified', 'rejected')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_gr_verification_status", "golden_records", type_="check")
    for col in ("verification_status", "display_name", "evidence"):
        op.drop_column("golden_records", col)
    op.drop_index("ix_es_failed", table_name="enriched_signals")
    op.drop_index("ix_es_cluster_collected", table_name="enriched_signals")
    op.drop_constraint("ck_es_classification_status", "enriched_signals", type_="check")
    for col in (
        "intent_stage",
        "sentiment_target",
        "topic_cluster",
        "classifier_model",
        "classification_attempts",
        "classification_status",
        "published_at",
        "author",
    ):
        op.drop_column("enriched_signals", col)
