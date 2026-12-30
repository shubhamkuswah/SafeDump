"""Add dry-run restore tracking columns to backups.

Revision ID: 0002_v030_features
Revises: 0001_initial_schema
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_v030_features"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("backups", sa.Column("dry_run_status", sa.String(length=32), nullable=True))
    op.add_column("backups", sa.Column("dry_run_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("backups", sa.Column("dry_run_details", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("backups", "dry_run_details")
    op.drop_column("backups", "dry_run_at")
    op.drop_column("backups", "dry_run_status")
