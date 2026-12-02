"""Run the production SELECTs against synthetic records in memory."""

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import CheckConstraint, MetaData, create_engine, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.base import Base
from app.models.account import Account
from app.models.budget import Budget
from app.models.category import Category
from app.models.enums import (
    AccountType,
    Frequency,
    GoalType,
    PaymentMode,
    RecurringKind,
    TxnSource,
    TxnType,
)
from app.models.goal import FinancialGoal
from app.models.profile import FinancialProfile
from app.models.recurring import RecurringPayment
from app.models.transaction import Transaction
from app.services import analytics, dashboard, forecast, health, insights, profile, reference_data
from app.services.transactions import TransactionFilters, get_transaction, list_transactions

AS_OF = date(2026, 11, 20)
MONTH = AS_OF.replace(day=1)


@pytest.fixture
def ledger():
    engine = create_engine("sqlite://")
    metadata = MetaData()
    for table in Base.metadata.tables.values():
        copy = table.to_metadata(metadata)
        # Model checks use PostgreSQL date, regex and EXTRACT syntax. These tests
        # exercise row selection against the models' actual columns and markers.
        for constraint in tuple(copy.constraints):
            if isinstance(constraint, CheckConstraint):
                copy.constraints.remove(constraint)
    metadata.create_all(engine)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


@pytest.mark.parametrize("real_source", [None, TxnSource.MANUAL, TxnSource.IMPORT])
def test_reports_keep_one_dataset(ledger, real_source):
    owner, other = uuid4(), uuid4()
    category = Category(name="Other expense", slug="other", kind=TxnType.EXPENSE, group="other")
    ledger.add(category)
    ledger.flush()
    demo_transaction = Transaction(
        user_id=owner,
        source=TxnSource.DEMO,
        amount=Decimal("900"),
        txn_date=AS_OF,
        txn_type=TxnType.INCOME,
        payment_mode=PaymentMode.OTHER,
        description="Demo income",
    )
    ledger.add_all(
        [
            demo_transaction,
            Transaction(
                user_id=other,
                source=TxnSource.IMPORT,
                amount=Decimal("999"),
                txn_date=AS_OF,
                txn_type=TxnType.INCOME,
                payment_mode=PaymentMode.OTHER,
                description="Other owner",
            ),
            Account(
                user_id=owner,
                name="Demo savings",
                account_type=AccountType.SAVINGS,
                current_balance=Decimal("5000"),
                balance_as_of=AS_OF,
                is_demo=True,
            ),
            Budget(
                user_id=owner,
                category_id=category.id,
                month=date(2026, 10, 1),
                limit_amount=Decimal("300"),
                is_demo=True,
            ),
            FinancialGoal(
                user_id=owner,
                name="Demo cash",
                goal_type=GoalType.EMERGENCY_FUND,
                target_amount=Decimal("300"),
                is_demo=True,
            ),
            FinancialProfile(user_id=owner, monthly_income=Decimal("900"), is_demo=True),
            RecurringPayment(
                user_id=owner,
                name="Demo bill",
                kind=RecurringKind.BILL,
                txn_type=TxnType.EXPENSE,
                frequency=Frequency.MONTHLY,
                amount=Decimal("100"),
                start_date=AS_OF,
                is_demo=True,
            ),
        ]
    )
    if real_source is not None:
        ledger.add(
            Transaction(
                user_id=owner,
                source=real_source,
                amount=Decimal("20"),
                txn_date=AS_OF,
                txn_type=TxnType.INCOME,
                payment_mode=PaymentMode.OTHER,
                description="Real income",
            )
        )
    ledger.flush()

    showing_demo = real_source is None
    expected = Decimal("900" if showing_demo else "20")
    items, count, pages = list_transactions(ledger, owner, TransactionFilters(), 1, 1)
    assert count == pages == len(items) == 1
    assert items[0].amount == expected
    if showing_demo:
        assert get_transaction(ledger, owner, demo_transaction.id) is demo_transaction
    else:
        with pytest.raises(AppError) as hidden:
            get_transaction(ledger, owner, demo_transaction.id)
        assert hidden.value.status_code == 404
    assert ledger.get(Transaction, demo_transaction.id) is demo_transaction
    assert analytics.fetch_records(ledger, owner, MONTH, AS_OF)[0].amount == expected
    assert dashboard.get_overview(ledger, owner, AS_OF).this_month.income == expected

    finance = forecast.load_finance(ledger, owner, AS_OF)
    assert [record.amount for record in finance.records] == [expected]
    leak_context = insights._context(ledger, owner, MONTH, AS_OF)
    assert [record.amount for record in leak_context.records] == [expected]
    assert bool(leak_context.tracked) is showing_demo
    assert bool(finance.accounts) is showing_demo
    assert bool(finance.tracked) is showing_demo
    assert bool(finance.profile) is showing_demo
    assert bool(health._budget_rows(ledger, owner, AS_OF)) is showing_demo
    assert bool(health._emergency_goals(ledger, owner)) is showing_demo
    assert bool(reference_data.list_accounts(ledger, owner)) is showing_demo
    assert profile.get_profile(ledger, owner).exists is showing_demo
    assert ledger.scalar(select(Transaction.id).where(Transaction.id == demo_transaction.id))


def test_real_row_outside_filtered_period_still_hides_demo(ledger):
    owner = uuid4()
    ledger.add_all(
        [
            Transaction(
                user_id=owner,
                source=source,
                amount=Decimal("100"),
                txn_date=day,
                txn_type=TxnType.INCOME,
                payment_mode=PaymentMode.OTHER,
                description="Income",
            )
            for source, day in ((TxnSource.DEMO, AS_OF), (TxnSource.IMPORT, date(2025, 1, 1)))
        ]
    )
    ledger.flush()
    assert analytics.fetch_records(ledger, owner, MONTH, AS_OF) == []
    result = list_transactions(ledger, owner, TransactionFilters(date_from=MONTH), 1, 10)
    assert result == ([], 0, 0)


def test_real_account_activates_real_view_before_first_import(ledger):
    owner = uuid4()
    ledger.add(
        Transaction(
            user_id=owner,
            source=TxnSource.DEMO,
            amount=Decimal("100"),
            txn_date=AS_OF,
            txn_type=TxnType.INCOME,
            payment_mode=PaymentMode.OTHER,
            description="Demo income",
        )
    )
    ledger.add(Account(user_id=owner, name="Real savings", account_type=AccountType.SAVINGS))
    ledger.flush()

    assert dashboard.get_overview(ledger, owner, AS_OF).this_month.income == Decimal("0")
    assert [account.name for account in reference_data.list_accounts(ledger, owner)] == [
        "Real savings"
    ]
