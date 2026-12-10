"""labels

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-11 16:00:00

Human Labels per (call, criterion, round): round 1 is the first pass, round 2 the blind
relabel (LLD §9.2, D54, D58). Criterion also takes `persona_fidelity` for the spot-check.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "labels",
        sa.Column("call_id", sa.Uuid(), sa.ForeignKey("calls.id"), nullable=False),
        sa.Column("criterion", sa.String(), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("value", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("value IN ('pass', 'fail', 'na')", name="labels_value_check"),
        sa.CheckConstraint("round IN (1, 2)", name="labels_round_check"),
        sa.PrimaryKeyConstraint("call_id", "criterion", "round"),
    )


def downgrade() -> None:
    op.drop_table("labels")
