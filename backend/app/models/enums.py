"""Enumerations stored as VARCHAR(20) + CHECK constraint (not native PG enums, which are
awkward to change in migrations). Values are part of the API contract."""

from enum import StrEnum


class TxnType(StrEnum):
    """Direction/meaning of money movement. Also used as Category.kind.

    - income: money earned (salary, freelance, interest)
    - expense: consumption, including loan EMIs
    - investment: SIP, FD, PPF, stocks; counts toward savings, never toward expenses
    - transfer: between the user's own accounts; excluded from all totals
    """

    INCOME = "income"
    EXPENSE = "expense"
    INVESTMENT = "investment"
    TRANSFER = "transfer"


class PaymentMode(StrEnum):
    UPI = "upi"
    DEBIT_CARD = "debit_card"
    CREDIT_CARD = "credit_card"
    NET_BANKING = "net_banking"
    BANK_TRANSFER = "bank_transfer"  # NEFT / IMPS / RTGS
    CASH = "cash"
    AUTO_DEBIT = "auto_debit"  # NACH / e-mandate (EMIs, SIPs)
    CHEQUE = "cheque"
    OTHER = "other"


class TxnSource(StrEnum):
    MANUAL = "manual"
    DEMO = "demo"
    IMPORT = "import"


class AccountType(StrEnum):
    SAVINGS = "savings"
    CURRENT = "current"
    CREDIT_CARD = "credit_card"
    WALLET = "wallet"
    CASH = "cash"
    LOAN = "loan"
    INVESTMENT = "investment"


class IncomeType(StrEnum):
    SALARIED = "salaried"
    SELF_EMPLOYED = "self_employed"
    BUSINESS = "business"
    FREELANCE = "freelance"
    OTHER = "other"


class TaxRegime(StrEnum):
    OLD = "old"
    NEW = "new"


class RiskAppetite(StrEnum):
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"


class RecurringKind(StrEnum):
    SALARY = "salary"
    RENT = "rent"
    EMI = "emi"
    SIP = "sip"
    BILL = "bill"
    SUBSCRIPTION = "subscription"
    INSURANCE = "insurance"
    OTHER = "other"


class RecurringSource(StrEnum):
    """How a recurring payment was created (migration 0003). Demo rows are still `manual`;
    they are identified as demo by `is_demo`."""

    MANUAL = "manual"
    DETECTED = "detected"


class Frequency(StrEnum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class GoalType(StrEnum):
    EMERGENCY_FUND = "emergency_fund"
    HOME = "home"
    EDUCATION = "education"
    RETIREMENT = "retirement"
    VEHICLE = "vehicle"
    TRAVEL = "travel"
    WEDDING = "wedding"
    OTHER = "other"


class GoalPriority(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class GoalStatus(StrEnum):
    ACTIVE = "active"
    ACHIEVED = "achieved"
    PAUSED = "paused"
