"""User-level data isolation helpers.

RULE: every query on a user-owned table must go through these helpers (or filter on
user_id explicitly). Lookups by id return None for rows owned by someone else, and the API
answers 404 (not 403), so one user can't learn whether another user's record exists.
"""

from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.mixins import UserOwnedMixin


def owned_select[T: UserOwnedMixin](model: type[T], user_id: UUID) -> Select[tuple[T]]:
    if not issubclass(model, UserOwnedMixin):
        raise TypeError(f"{model.__name__} is not user-owned")
    return select(model).where(model.user_id == user_id)


def get_owned[T: UserOwnedMixin](
    db: Session, model: type[T], obj_id: UUID, user_id: UUID
) -> T | None:
    return db.scalar(owned_select(model, user_id).where(model.id == obj_id))


def owned_columns_select(model: type[UserOwnedMixin], user_id: UUID, *columns) -> Select:
    """Like owned_select but returns only the given columns (for read-only aggregation)."""
    if not issubclass(model, UserOwnedMixin):
        raise TypeError(f"{model.__name__} is not user-owned")
    return select(*columns).where(model.user_id == user_id)


def visible_categories_select(user_id: UUID) -> Select[tuple[Category]]:
    """System categories (user_id IS NULL) plus the user's own custom categories."""
    return select(Category).where(or_(Category.user_id.is_(None), Category.user_id == user_id))


def get_visible_category(db: Session, category_id: UUID, user_id: UUID) -> Category | None:
    return db.scalar(visible_categories_select(user_id).where(Category.id == category_id))
