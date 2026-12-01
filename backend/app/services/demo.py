"""Load fictional demo data into ONE user's account (the caller's), for development only.

Safety rules (enforced here, and again in the API/CLI layers):
1. Every read, insert and delete is filtered by the target user's id.
2. Demo rows are marked (transactions.source = 'demo'; is_demo = true elsewhere). Reset deletes
   only marked rows, never anything else.
3. If the user has ANY non-demo financial data, loading and resetting are both refused, so real
   data is never mixed with, overwritten by, or deleted alongside demo data.
4. Replacing existing demo data requires reset=True plus the exact confirmation phrase.
5. Only allowed when ENVIRONMENT=development.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.demo.generator import DemoDataset, generate_demo_dataset, next_due
from app.models.account import Account
from app.models.budget import Budget
from app.models.enums import TxnSource
from app.models.goal import FinancialGoal
from app.models.profile import FinancialProfile
from app.models.recurring import RecurringPayment
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.models.transaction import Transaction

RESET_CONFIRMATION = "RESET DEMO DATA"

# (model, condition that marks a row as demo data)
_FLAGGED = (
    (Transaction, Transaction.source == TxnSource.DEMO),
    (Budget, Budget.is_demo.is_(True)),
    (FinancialGoal, FinancialGoal.is_demo.is_(True)),
    (RecurringPayment, RecurringPayment.is_demo.is_(True)),
    (Account, Account.is_demo.is_(True)),
    (FinancialProfile, FinancialProfile.is_demo.is_(True)),
)  # deletion order respects foreign keys


@dataclass(frozen=True)
class DemoLoadResult:
    reset: bool
    date_from: date
    date_to: date
    accounts: int
    transactions: int
    recurring_payments: int
    goals: int
    budgets: int
    profile_created: bool


def ensure_development() -> None:
    if get_settings().environment != "development":
        raise AppError(404, "NOT_FOUND", "Not Found")


def check_reset_confirmation(reset: bool, confirm: str | None) -> None:
    if reset and confirm != RESET_CONFIRMATION:
        raise AppError(
            422,
            "CONFIRMATION_REQUIRED",
            f'To replace existing demo data, send reset=true and confirm="{RESET_CONFIRMATION}"',
        )


def _has_rows(db: Session, user_id: UUID, *, demo: bool) -> bool:
    for model, is_demo in _FLAGGED:
        marker = is_demo if demo else ~is_demo
        if db.scalar(select(exists().where(model.user_id == user_id, marker))):
            return True
    return False


def has_real_data(db: Session, user_id: UUID) -> bool:
    return _has_rows(db, user_id, demo=False)


def has_demo_data(db: Session, user_id: UUID) -> bool:
    return _has_rows(db, user_id, demo=True)


def _delete_demo_rows(db: Session, user_id: UUID) -> None:
    for model, is_demo in _FLAGGED:
        db.execute(delete(model).where(model.user_id == user_id, is_demo))


def _insert(db: Session, user_id: UUID, data: DemoDataset, today: date) -> DemoLoadResult:
    cat = {slug: c.id for slug, c in SYSTEM_CATEGORIES_BY_SLUG.items()}

    db.add(
        FinancialProfile(
            user_id=user_id,
            monthly_income=data.profile.monthly_income,
            income_type=data.profile.income_type,
            dependents=data.profile.dependents,
            city_tier=data.profile.city_tier,
            tax_regime=data.profile.tax_regime,
            risk_appetite=data.profile.risk_appetite,
            emergency_fund_target_months=data.profile.emergency_fund_target_months,
            is_demo=True,
        )
    )

    accounts = {
        a.key: Account(
            user_id=user_id,
            name=a.name,
            account_type=a.account_type,
            institution=a.institution,
            last4=a.last4,
            is_demo=True,
        )
        for a in data.accounts
    }
    db.add_all(accounts.values())
    db.flush()

    recurring = {
        r.key: RecurringPayment(
            user_id=user_id,
            name=r.name,
            merchant=r.merchant,
            kind=r.kind,
            txn_type=r.txn_type,
            amount=r.amount,
            frequency=r.frequency,
            day_of_month=r.day_of_month,
            start_date=data.start_date,
            next_due_date=next_due(r.day_of_month, today),
            category_id=cat[r.category_slug],
            account_id=accounts[r.account_key].id,
            is_demo=True,
        )
        for r in data.recurring
    }
    db.add_all(recurring.values())
    db.flush()

    db.add_all(
        Transaction(
            user_id=user_id,
            txn_date=t.txn_date,
            txn_type=t.txn_type,
            amount=t.amount,
            category_id=cat[t.category_slug],
            description=t.description,
            merchant=t.merchant,
            payment_mode=t.payment_mode,
            account_id=accounts[t.account_key].id,
            recurring_payment_id=recurring[t.recurring_key].id if t.recurring_key else None,
            source=TxnSource.DEMO,
        )
        for t in data.transactions
    )
    db.add_all(
        FinancialGoal(
            user_id=user_id,
            name=g.name,
            goal_type=g.goal_type,
            target_amount=g.target_amount,
            current_amount=g.current_amount,
            target_date=g.target_date,
            priority=g.priority,
            is_demo=True,
        )
        for g in data.goals
    )
    db.add_all(
        Budget(
            user_id=user_id,
            category_id=cat[b.category_slug],
            month=b.month,
            limit_amount=b.limit_amount,
            is_demo=True,
        )
        for b in data.budgets
    )
    return DemoLoadResult(
        reset=False,
        date_from=data.start_date,
        date_to=data.end_date,
        accounts=len(data.accounts),
        transactions=len(data.transactions),
        recurring_payments=len(data.recurring),
        goals=len(data.goals),
        budgets=len(data.budgets),
        profile_created=True,
    )


def load_demo_data(
    db: Session, user_id: UUID, today: date, *, reset: bool = False, confirm: str | None = None
) -> DemoLoadResult:
    ensure_development()
    check_reset_confirmation(reset, confirm)
    if has_real_data(db, user_id):
        raise AppError(
            409,
            "USER_HAS_REAL_DATA",
            "This account already has non-demo financial data; demo data was not loaded "
            "and nothing was changed.",
        )
    existing = has_demo_data(db, user_id)
    if existing and not reset:
        raise AppError(
            409,
            "DEMO_DATA_EXISTS",
            "Demo data is already loaded. Send reset=true with the confirmation phrase to "
            "replace it.",
        )
    if existing:
        _delete_demo_rows(db, user_id)
        db.flush()
    result = _insert(db, user_id, generate_demo_dataset(today), today)
    db.commit()
    return DemoLoadResult(**{**result.__dict__, "reset": existing})
