"""Add heartbeat_url_encrypted to backup_profiles and api_tokens table.

Revision ID: 0006_v080_features
Revises: 0005_v070_features
Create Date: 2026-12-31
"""
import sqlalchemy as sa
from alembic import op

revision = "0006_v080_features"
down_revision = "0005_v070_features"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    profile_cols = {c["name"] for c in inspector.get_columns("backup_profiles")}
    if "heartbeat_url_encrypted" not in profile_cols:
        op.add_column("backup_profiles", sa.Column("heartbeat_url_encrypted", sa.String(), nullable=True))

    if "api_tokens" not in inspector.get_table_names():
        op.create_table(
            "api_tokens",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(100), nullable=False),
            sa.Column("token_prefix", sa.String(20), nullable=False),
            sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
            sa.Column("scopes", sa.String(255), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_api_tokens_id", "api_tokens", ["id"])
        op.create_index("ix_api_tokens_user_id", "api_tokens", ["user_id"])
        op.create_index("ix_api_tokens_token_hash", "api_tokens", ["token_hash"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "api_tokens" in inspector.get_table_names():
        op.drop_table("api_tokens")
    profile_cols = {c["name"] for c in inspector.get_columns("backup_profiles")}
    if "heartbeat_url_encrypted" in profile_cols:
        op.drop_column("backup_profiles", "heartbeat_url_encrypted")
