"""accounts: users, repository owners, owned audit events, who pays for an investigation

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-17 00:30:00

Existing repositories and audit events belong to the owner account created here.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    users = op.create_table(
        "app_user",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("handle", sa.String(length=320), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("github_login", sa.String(length=64), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("is_admin", sa.Boolean(), nullable=False),
        sa.Column("ai_provider", sa.String(length=32), nullable=True),
        sa.Column("ai_model", sa.String(length=200), nullable=True),
        sa.Column("ai_key", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("handle"),
        sa.UniqueConstraint("email"),
        sa.UniqueConstraint("github_login"),
    )
    op.bulk_insert(
        users, [{"id": 1, "handle": "owner", "is_admin": True, "created_at": datetime.now(UTC)}]
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("SELECT setval(pg_get_serial_sequence('app_user', 'id'), 1)")

    with op.batch_alter_table("repository") as batch:
        batch.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_repository_owner", "app_user", ["owner_id"], ["id"], ondelete="CASCADE"
        )
        batch.drop_constraint("uq_repository_url", type_="unique")
        batch.create_unique_constraint("uq_repository_owner_url", ["owner_id", "url"])
    op.execute("UPDATE repository SET owner_id = 1")

    with op.batch_alter_table("audit_event") as batch:
        batch.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
        batch.create_index("ix_audit_event_owner_id", ["owner_id"])
    op.execute("UPDATE audit_event SET owner_id = 1")

    with op.batch_alter_table("investigation") as batch:
        batch.add_column(
            sa.Column("key_source", sa.String(length=8), nullable=False, server_default="server")
        )
        batch.add_column(sa.Column("requested_by", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("investigation") as batch:
        batch.drop_column("requested_by")
        batch.drop_column("key_source")
    with op.batch_alter_table("audit_event") as batch:
        batch.drop_index("ix_audit_event_owner_id")
        batch.drop_column("owner_id")
    with op.batch_alter_table("repository") as batch:
        batch.drop_constraint("uq_repository_owner_url", type_="unique")
        batch.create_unique_constraint("uq_repository_url", ["url"])
        batch.drop_constraint("fk_repository_owner", type_="foreignkey")
        batch.drop_column("owner_id")
    op.drop_table("app_user")
