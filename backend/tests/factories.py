"""Helpers for integration tests: create users/rows directly through the session."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.models.account import Account
from app.models.category import Category
from app.models.enums import AccountType, PaymentMode, TxnType
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.models.transaction import Transaction
from app.models.user import User


def make_user(db: Session, email: str, name: str = "Test User") -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash=hash_password("Test-Password-1"), full_name=name)
    db.add(user)
    db.flush()
    token, _ = create_access_token(user.id)
    return user, {"Authorization": f"Bearer {token}"}


def make_account(db: Session, user: User, name: str = "Savings A/c") -> Account:
    acc = Account(user_id=user.id, name=name, account_type=AccountType.SAVINGS, last4="1234")
    db.add(acc)
    db.flush()
    return acc


def make_custom_category(db: Session, user: User, slug: str = "pets") -> Category:
    cat = Category(
        user_id=user.id, slug=slug, name=slug.title(), kind=TxnType.EXPENSE, group="Custom"
    )
    db.add(cat)
    db.flush()
    return cat


def make_txn(
    db: Session,
    user: User,
    *,
    amount: str = "100.00",
    txn_type: TxnType = TxnType.EXPENSE,
    txn_date: date = date(2026, 11, 10),
    category_slug: str | None = "groceries",
    merchant: str | None = None,
    description: str = "test",
) -> Transaction:
    txn = Transaction(
        user_id=user.id,
        amount=Decimal(amount),
        txn_type=txn_type,
        txn_date=txn_date,
        description=description,
        merchant=merchant,
        payment_mode=PaymentMode.UPI,
        category_id=SYSTEM_CATEGORIES_BY_SLUG[category_slug].id if category_slug else None,
    )
    db.add(txn)
    db.flush()
    return txn


def cat_id(slug: str) -> str:
    return str(SYSTEM_CATEGORIES_BY_SLUG[slug].id)


def random_id() -> str:
    return str(uuid.uuid4())
