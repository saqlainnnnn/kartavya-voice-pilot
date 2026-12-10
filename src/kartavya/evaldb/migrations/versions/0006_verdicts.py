"""verdicts

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11 14:00:00

One Judge Verdict per (call, criterion, prompt version, model id), never overwritten (LLD
§9.2, D51).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verdicts",
        sa.Column("call_id", sa.Uuid(), sa.ForeignKey("calls.id"), nullable=False),
        sa.Column("criterion", sa.String(), nullable=False),
        sa.Column("prompt_version", sa.String(), nullable=False),
        sa.Column("prompt_hash", sa.String(), nullable=False),
        sa.Column("model_id", sa.String(), nullable=False),
        sa.Column("verdict", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence_turns", postgresql.ARRAY(sa.Integer()), nullable=False),
        sa.Column("usage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("verdict IN ('pass', 'fail', 'unknown')", name="verdicts_verdict_check"),
        sa.PrimaryKeyConstraint("call_id", "criterion", "prompt_version", "model_id"),
    )


def downgrade() -> None:
    op.drop_table("verdicts")
