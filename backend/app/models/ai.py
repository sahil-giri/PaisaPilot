from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UserOwnedMixin, UUIDPrimaryKeyMixin


class AIConversation(UUIDPrimaryKeyMixin, TimestampMixin, UserOwnedMixin, Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (Index("ix_ai_conversations_owner_updated", "user_id", "updated_at", "id"),)

    message_count: Mapped[int] = mapped_column(default=0, server_default="0")


class AIMessage(Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_ai_message_role"),
        CheckConstraint(
            "(role = 'user' AND source IS NULL) OR "
            "(role = 'assistant' AND source IS NOT NULL AND source IN ('mock', 'openai'))",
            name="ck_ai_message_source",
        ),
    )

    conversation_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("ai_conversations.id", ondelete="CASCADE"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(9))
    content: Mapped[str] = mapped_column(String(3000))
    source: Mapped[str | None] = mapped_column(String(6))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
