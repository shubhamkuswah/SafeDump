"""Add auto_verify column to backup_profiles.

Revision ID: 0003_auto_verify
Revises: 0002_v030_features
Create Date: 2026-12-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_auto_verify"
down_revision: Union[str, None] = "0002_v030_features"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "backup_profiles",
        sa.Column("auto_verify", sa.Boolean(), nullable=True, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("backup_profiles", "auto_verify")
