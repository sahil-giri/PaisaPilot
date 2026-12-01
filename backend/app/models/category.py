import uuid

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import TxnType
from app.models.mixins import TimestampMixin, UUIDPrimaryKeyMixin
from app.models.types import enum_check, enum_type


class Category(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Transaction category. user_id IS NULL for system categories (visible to everyone);
    otherwise a user's custom category (visible only to that user).

    Not UserOwnedMixin because user_id is nullable; query via scoping.visible_categories_select.
    """

    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("user_id", "slug", name="uq_categories_user_id_slug"),
        Index(
            "uq_categories_system_slug",
            "slug",
            unique=True,
            postgresql_where=text("user_id IS NULL"),
        ),
        enum_check("kind", TxnType),
    )

    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    slug: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[TxnType] = mapped_column(enum_type(TxnType), nullable=False)
    group: Mapped[str] = mapped_column(String(40), nullable=False)
    is_essential: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
