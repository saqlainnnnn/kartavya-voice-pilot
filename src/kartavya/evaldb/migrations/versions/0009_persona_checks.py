"""persona_checks

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-11 20:00:00

One persona-fidelity check per (call, model, prompt hash): does the Borrower read as its
Persona? (LLD §9.2, §9.7, D59). Never overwritten.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "persona_checks",
        sa.Column("call_id", sa.Uuid(), sa.ForeignKey("calls.id"), nullable=False),
        sa.Column("model_id", sa.String(), nullable=False),
        sa.Column("prompt_hash", sa.String(), nullable=False),
        sa.Column("verdict", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("usage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('pass', 'fail', 'unknown')", name="persona_checks_verdict_check"
        ),
        sa.PrimaryKeyConstraint("call_id", "model_id", "prompt_hash"),
    )


def downgrade() -> None:
    op.drop_table("persona_checks")
