"""labelling run kind

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 12:00:00

Planted-failure and labelling calls run under their own kind, `labelling`, which no
report metric counts (LLD §9.2).
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("runs_kind_check", "runs", type_="check")
    op.create_check_constraint(
        "runs_kind_check", "runs", "kind IN ('counted', 'dev', 'manual', 'labelling')"
    )


def downgrade() -> None:
    op.drop_constraint("runs_kind_check", "runs", type_="check")
    op.create_check_constraint("runs_kind_check", "runs", "kind IN ('counted', 'dev', 'manual')")
