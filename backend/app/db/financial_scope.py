"""Choose one financial dataset for the authenticated owner.

Any real financial row makes real data authoritative, even outside the report's
date range. Otherwise the user's demo rows are visible. This is derived from
persisted markers on each read and does not change or remove either dataset.
"""

from uuid import UUID

from sqlalchemy import case, exists, not_, or_

from app.db.scoping import owned_columns_select, owned_select
from app.models.account import Account
from app.models.budget import Budget
from app.models.enums import TxnSource
from app.models.goal import FinancialGoal
from app.models.profile import FinancialProfile
from app.models.recurring import RecurringPayment
from app.models.transaction import Transaction

DEMO_MARKERS = {
    Transaction: Transaction.source == TxnSource.DEMO,
    Budget: Budget.is_demo.is_(True),
    FinancialGoal: FinancialGoal.is_demo.is_(True),
    RecurringPayment: RecurringPayment.is_demo.is_(True),
    Account: Account.is_demo.is_(True),
    FinancialProfile: FinancialProfile.is_demo.is_(True),
}


def has_real_finance(user_id: UUID):
    return or_(
        *(
            exists().where(model.user_id == user_id, not_(marker)).correlate(None)
            for model, marker in DEMO_MARKERS.items()
        )
    )


def financial_select(model, user_id: UUID, *columns):
    """Owner and dataset filters apply together, before report and paging filters."""
    statement = (
        owned_columns_select(model, user_id, *columns) if columns else owned_select(model, user_id)
    )
    marker = DEMO_MARKERS[model]
    return statement.where(case((has_real_finance(user_id), not_(marker)), else_=marker))


def get_financial_owned(db, model, obj_id: UUID, user_id: UUID):
    return db.scalar(financial_select(model, user_id).where(model.id == obj_id))
