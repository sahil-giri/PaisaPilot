"""Import every model here so Alembic's autogenerate sees the full metadata."""

from app.models.account import Account
from app.models.ai import AIConversation, AIMessage
from app.models.budget import Budget
from app.models.category import Category
from app.models.goal import FinancialGoal
from app.models.profile import FinancialProfile
from app.models.recurring import RecurringPayment
from app.models.statement_import import StatementImport
from app.models.transaction import Transaction
from app.models.user import User

__all__ = [
    "AIConversation",
    "AIMessage",
    "Account",
    "Budget",
    "Category",
    "FinancialGoal",
    "FinancialProfile",
    "RecurringPayment",
    "StatementImport",
    "Transaction",
    "User",
]
