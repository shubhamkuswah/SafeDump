"""Add Redis/SQLite enum values, scheduled dry-run verification columns, and audit_logs table.

Revision ID: 0005_v070_features
Revises: 0004_mongodb_and_user_alerts
Create Date: 2026-12-31
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_v070_features"
down_revision = "0004_mongodb_and_user_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'REDIS'")
            op.execute("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'SQLITE'")
            op.execute("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'redis'")
            op.execute("ALTER TYPE databasetype ADD VALUE IF NOT EXISTS 'sqlite'")

    inspector = sa.inspect(bind)
    profile_cols = {c["name"] for c in inspector.get_columns("backup_profiles")}
    for col_name, col_type in [
        ("verify_schedule_cron", sa.String()),
        ("verify_target_host", sa.String()),
        ("verify_target_port", sa.Integer()),
        ("verify_target_database", sa.String()),
        ("verify_target_username", sa.String()),
        ("verify_target_password_encrypted", sa.String()),
    ]:
        if col_name not in profile_cols:
            op.add_column("backup_profiles", sa.Column(col_name, col_type, nullable=True))

    if "audit_logs" not in inspector.get_table_names():
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("username", sa.String(64), nullable=False),
            sa.Column("action", sa.String(64), nullable=False),
            sa.Column("resource_type", sa.String(32), nullable=False),
            sa.Column("resource_id", sa.Integer(), nullable=True),
            sa.Column("summary", sa.String(500), nullable=False),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_audit_logs_id", "audit_logs", ["id"])
        op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
        op.create_index("ix_audit_logs_action", "audit_logs", ["action"])
        op.create_index("ix_audit_logs_resource_type", "audit_logs", ["resource_type"])
        op.create_index("ix_audit_logs_created_at", "audit_logs", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "audit_logs" in inspector.get_table_names():
        op.drop_table("audit_logs")
    profile_cols = {c["name"] for c in inspector.get_columns("backup_profiles")}
    for col_name in [
        "verify_target_password_encrypted",
        "verify_target_username",
        "verify_target_database",
        "verify_target_port",
        "verify_target_host",
        "verify_schedule_cron",
    ]:
        if col_name in profile_cols:
            op.drop_column("backup_profiles", col_name)
