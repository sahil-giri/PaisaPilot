import uuid

import pytest
from sqlalchemy import String
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db.scoping import owned_select
from app.models.mixins import UserOwnedMixin, UUIDPrimaryKeyMixin
from app.models.user import User


class _TestBase(DeclarativeBase):
    pass


class _Note(UUIDPrimaryKeyMixin, UserOwnedMixin, _TestBase):
    """Throwaway user-owned model, on its own metadata so it never reaches migrations."""

    __tablename__ = "notes"
    body: Mapped[str] = mapped_column(String(10))


def test_owned_select_always_filters_by_user():
    uid = uuid.uuid4()
    sql = str(
        owned_select(_Note, uid).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "WHERE notes.user_id = " in sql
    assert str(uid).replace("-", "") in sql.replace("-", "")


def test_owned_select_refuses_non_owned_models():
    with pytest.raises(TypeError):
        owned_select(User, uuid.uuid4())
