"""add article cover url

Revision ID: 09f1c3613cef
Revises: d8e4f1a2b6c9
Create Date: 2026-11-19 19:34:52.224463

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "09f1c3613cef"
down_revision: str | None = "d8e4f1a2b6c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("article", sa.Column("cover_url", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("article", "cover_url")
