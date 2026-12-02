"""Read-only lookups used by the frontend: categories and accounts."""

from uuid import UUID

from sqlalchemy import Select, case
from sqlalchemy.orm import Session

from app.db.financial_scope import financial_select
from app.db.scoping import visible_categories_select
from app.models.account import Account
from app.models.category import Category
from app.models.enums import TxnType

_KIND_ORDER = case({kind.value: i for i, kind in enumerate(TxnType)}, value=Category.kind, else_=99)


def categories_query(user_id: UUID, kind: TxnType | None = None) -> Select[tuple[Category]]:
    q = visible_categories_select(user_id)
    if kind is not None:
        q = q.where(Category.kind == kind)
    return q.order_by(_KIND_ORDER, Category.group, Category.name, Category.id)


def list_categories(db: Session, user_id: UUID, kind: TxnType | None = None) -> list[Category]:
    return list(db.scalars(categories_query(user_id, kind)))


def accounts_query(user_id: UUID) -> Select[tuple[Account]]:
    return financial_select(Account, user_id).order_by(Account.name, Account.id)


def list_accounts(db: Session, user_id: UUID) -> list[Account]:
    return list(db.scalars(accounts_query(user_id)))
