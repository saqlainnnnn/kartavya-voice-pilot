"""seed sets

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10 12:00:00

Seeds belong to a named set (`pilot`, later `labelling`, `ab`, `v3`), selected with
`--seeds <set>:<n>` (LLD §8.3). Existing seeds are backfilled from their id prefix.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("seeds", sa.Column("set_name", sa.String(), nullable=True))
    op.execute("UPDATE seeds SET set_name = split_part(id, '-', 1)")
    op.alter_column("seeds", "set_name", nullable=False)
    op.create_index(op.f("ix_seeds_set_name"), "seeds", ["set_name"])


def downgrade() -> None:
    op.drop_index(op.f("ix_seeds_set_name"), table_name="seeds")
    op.drop_column("seeds", "set_name")
