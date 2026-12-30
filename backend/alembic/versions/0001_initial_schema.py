"""Initial SafeDump schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

database_type_enum = sa.Enum("postgresql", "mysql", "mariadb", name="databasetype")
backup_status_enum = sa.Enum("pending", "in_progress", "completed", "failed", name="backupstatus")
restore_status_enum = sa.Enum("pending", "in_progress", "completed", "failed", name="restorestatus")


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_users_id", "users", ["id"])
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "backup_profiles",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("database_type", database_type_enum, nullable=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("database_name", sa.String(), nullable=False),
        sa.Column("username", sa.String(), nullable=False),
        sa.Column("encrypted_password", sa.String(), nullable=False),
        sa.Column("schedule_cron", sa.String(), nullable=True),
        sa.Column("retention_days", sa.Integer(), nullable=True, server_default="30"),
        sa.Column("compression", sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column("encryption", sa.Boolean(), nullable=True, server_default=sa.false()),
        sa.Column("is_paused", sa.Boolean(), nullable=True, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_backup_profiles_id", "backup_profiles", ["id"])

    op.create_table(
        "backups",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("backup_profiles.id"), nullable=False),
        sa.Column("status", backup_status_enum, nullable=True),
        sa.Column("file_path", sa.String(), nullable=True),
        sa.Column("file_size", sa.Integer(), nullable=True),
        sa.Column("checksum", sa.String(length=64), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_backups_id", "backups", ["id"])

    op.create_table(
        "restores",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("backup_id", sa.Integer(), sa.ForeignKey("backups.id"), nullable=False),
        sa.Column("status", restore_status_enum, nullable=True),
        sa.Column("target_host", sa.String(), nullable=False),
        sa.Column("target_port", sa.Integer(), nullable=False),
        sa.Column("target_database", sa.String(), nullable=False),
        sa.Column("target_username", sa.String(), nullable=False),
        sa.Column("target_password", sa.String(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_restores_id", "restores", ["id"])


def downgrade() -> None:
    op.drop_index("ix_restores_id", table_name="restores")
    op.drop_table("restores")
    op.drop_index("ix_backups_id", table_name="backups")
    op.drop_table("backups")
    op.drop_index("ix_backup_profiles_id", table_name="backup_profiles")
    op.drop_table("backup_profiles")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_index("ix_users_id", table_name="users")
    op.drop_table("users")
    restore_status_enum.drop(op.get_bind(), checkfirst=True)
    backup_status_enum.drop(op.get_bind(), checkfirst=True)
    database_type_enum.drop(op.get_bind(), checkfirst=True)
