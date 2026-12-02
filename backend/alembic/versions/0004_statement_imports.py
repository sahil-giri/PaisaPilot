"""Add owner-scoped statement previews and import history.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "statement_imports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("file_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("rows", sa.JSON(none_as_null=True)),
        sa.Column("confirmation_key", sa.String(64)),
        sa.Column("accepted_rows", sa.JSON(none_as_null=True)),
        sa.Column("counts", sa.JSON(none_as_null=True)),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_statement_imports")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_statement_imports_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["account_id", "user_id"],
            ["accounts.id", "accounts.user_id"],
            name=op.f("fk_statement_imports_account_id_accounts"),
        ),
    )
    op.create_index(op.f("ix_statement_imports_user_id"), "statement_imports", ["user_id"])
    op.create_index(
        "ix_statement_imports_owner_account_file",
        "statement_imports",
        ["user_id", "account_id", "file_hash"],
    )
    op.create_index(
        "ix_statement_imports_owner_confirmed",
        "statement_imports",
        ["user_id", "confirmed_at", "id"],
    )
    op.create_index("ix_statement_imports_expires_at", "statement_imports", ["expires_at"])


def downgrade() -> None:
    op.execute("LOCK TABLE statement_imports IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM statement_imports) THEN
                RAISE EXCEPTION 'Refusing to remove statement import records';
            END IF;
        END $$;
    """)
    op.drop_table("statement_imports")
