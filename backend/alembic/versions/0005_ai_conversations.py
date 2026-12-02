"""Add AI conversation history.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("message_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_ai_conversations_user_id", "ai_conversations", ["user_id"])
    op.create_index(
        "ix_ai_conversations_owner_updated", "ai_conversations", ["user_id", "updated_at", "id"]
    )
    op.create_table(
        "ai_messages",
        sa.Column(
            "conversation_id",
            sa.Uuid(),
            sa.ForeignKey("ai_conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("sequence", sa.Integer(), primary_key=True),
        sa.Column("role", sa.String(9), nullable=False),
        sa.Column("content", sa.String(3000), nullable=False),
        sa.Column("source", sa.String(6), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_ai_message_role"),
        sa.CheckConstraint(
            "(role = 'user' AND source IS NULL) OR "
            "(role = 'assistant' AND source IS NOT NULL AND source IN ('mock', 'openai'))",
            name="ck_ai_message_source",
        ),
    )


def downgrade():
    op.drop_table("ai_messages")
    op.drop_table("ai_conversations")
