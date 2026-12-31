"""Add mongodb enum value and user_alert_settings table.

Revision ID: 0004_mongodb_and_user_alerts
Revises: 0003_auto_verify
Create Date: 2026-12-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_mongodb_and_user_alerts"
down_revision: Union[str, None] = "0003_auto_verify"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ALTER TYPE ... ADD VALUE must execute outside a transaction in PostgreSQL.
    # Add both casings safely depending on whether DB was bootstrapped by SQLAlchemy (UPPER) or Alembic (lower).
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'MONGODB'")
        op.execute("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'mongodb'")

    op.create_table(
        "user_alert_settings",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), unique=True, nullable=False),
        sa.Column("webhook_enabled", sa.Boolean(), nullable=True, server_default=sa.false()),
        sa.Column("webhook_url_encrypted", sa.String(), nullable=True),
        sa.Column("email_enabled", sa.Boolean(), nullable=True, server_default=sa.false()),
        sa.Column("alert_email_to", sa.String(), nullable=True),
        sa.Column("notify_on_backup_failure", sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column("notify_on_restore_failure", sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column("notify_on_verify_failure", sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_user_alert_settings_id", "user_alert_settings", ["id"])


def downgrade() -> None:
    op.drop_index("ix_user_alert_settings_id", table_name="user_alert_settings")
    op.drop_table("user_alert_settings")
