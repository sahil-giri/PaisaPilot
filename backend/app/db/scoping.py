"""User-level data isolation helpers.

RULE: every query on a user-owned table must go through these helpers (or filter on
user_id explicitly). Lookups by id return None for rows owned by someone else, and the API
answers 404 (not 403), so one user can't learn whether another user's record exists.
"""

from uuid import UUID

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.mixins import UserOwnedMixin


def owned_select[T: UserOwnedMixin](model: type[T], user_id: UUID) -> Select[tuple[T]]:
    if not issubclass(model, UserOwnedMixin):
        raise TypeError(f"{model.__name__} is not user-owned")
    return select(model).where(model.user_id == user_id)


def get_owned[T: UserOwnedMixin](
    db: Session, model: type[T], obj_id: UUID, user_id: UUID
) -> T | None:
    return db.scalar(owned_select(model, user_id).where(model.id == obj_id))
