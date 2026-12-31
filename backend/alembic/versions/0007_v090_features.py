"""Add storage_destinations table, 3-2-1 replication columns, and Object Lock columns.

Revision ID: 0007_v090_features
Revises: 0006_v080_features
Create Date: 2026-12-31
"""
import sqlalchemy as sa
from alembic import op

revision = "0007_v090_features"
down_revision = "0006_v080_features"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "storage_destinations" not in inspector.get_table_names():
        op.create_table(
            "storage_destinations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("provider", sa.String(32), nullable=False, server_default="s3"),
            sa.Column("endpoint", sa.String(255), nullable=False),
            sa.Column("external_url", sa.String(255), nullable=True),
            sa.Column("bucket", sa.String(255), nullable=False),
            sa.Column("region", sa.String(64), nullable=True),
            sa.Column("use_ssl", sa.Boolean(), server_default=sa.text("true")),
            sa.Column("access_key_encrypted", sa.String(), nullable=False),
            sa.Column("secret_key_encrypted", sa.String(), nullable=False),
            sa.Column("object_lock_enabled", sa.Boolean(), server_default=sa.text("false")),
            sa.Column("object_lock_mode", sa.String(16), nullable=True),
            sa.Column("object_lock_days", sa.Integer(), server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_storage_destinations_id", "storage_destinations", ["id"])
        op.create_index("ix_storage_destinations_user_id", "storage_destinations", ["user_id"])

    profile_cols = {c["name"] for c in inspector.get_columns("backup_profiles")}
    for col in ("primary_destination_id", "secondary_destination_id"):
        if col not in profile_cols:
            op.add_column(
                "backup_profiles",
                sa.Column(col, sa.Integer(), sa.ForeignKey("storage_destinations.id", ondelete="SET NULL"), nullable=True),
            )

    backup_cols = {c["name"] for c in inspector.get_columns("backups")}
    for col_name, col_type in [
        ("storage_destination_id", sa.Integer()),
        ("replica_destination_id", sa.Integer()),
        ("replica_file_path", sa.String()),
        ("replica_status", sa.String(24)),
        ("replica_error", sa.Text()),
        ("object_lock_until", sa.DateTime(timezone=True)),
        ("object_lock_mode", sa.String(16)),
    ]:
        if col_name not in backup_cols:
            fk = (
                sa.ForeignKey("storage_destinations.id", ondelete="SET NULL")
                if col_name in ("storage_destination_id", "replica_destination_id")
                else None
            )
            if fk is not None:
                op.add_column("backups", sa.Column(col_name, col_type, fk, nullable=True))
            else:
                op.add_column("backups", sa.Column(col_name, col_type, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    backup_cols = {c["name"] for c in inspector.get_columns("backups")}
    for col in (
        "object_lock_mode",
        "object_lock_until",
        "replica_error",
        "replica_status",
        "replica_file_path",
        "replica_destination_id",
        "storage_destination_id",
    ):
        if col in backup_cols:
            op.drop_column("backups", col)
    profile_cols = {c["name"] for c in inspector.get_columns("backup_profiles")}
    for col in ("secondary_destination_id", "primary_destination_id"):
        if col in profile_cols:
            op.drop_column("backup_profiles", col)
    if "storage_destinations" in inspector.get_table_names():
        op.drop_table("storage_destinations")
