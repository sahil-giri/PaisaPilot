"""System categories, shared by all users (categories.user_id IS NULL).

IDs are deterministic (uuid5 of the slug) so they are identical in every environment and can
be referenced by demo data and the frontend. Migration 0002 inserts a frozen copy of the first
32 entries and migration 0003 adds `bank_charges`; a test checks the migrations' frozen lists
never drift from this one.
"""

import uuid
from dataclasses import dataclass

from app.models.enums import TxnType

CATEGORY_NAMESPACE = uuid.UUID("5d6c2f1e-8a4b-4c3d-9e7f-1a2b3c4d5e6f")


def system_category_id(slug: str) -> uuid.UUID:
    return uuid.uuid5(CATEGORY_NAMESPACE, f"paisapilot:category:{slug}")


@dataclass(frozen=True)
class SystemCategory:
    slug: str
    name: str
    kind: TxnType
    group: str
    is_essential: bool = False

    @property
    def id(self) -> uuid.UUID:
        return system_category_id(self.slug)


_I, _E, _V, _T = TxnType.INCOME, TxnType.EXPENSE, TxnType.INVESTMENT, TxnType.TRANSFER

SYSTEM_CATEGORIES: tuple[SystemCategory, ...] = (
    # Income
    SystemCategory("salary", "Salary", _I, "Income"),
    SystemCategory("freelance", "Freelance & Business", _I, "Income"),
    SystemCategory("interest_dividends", "Interest & Dividends", _I, "Income"),
    SystemCategory("refunds_cashback", "Refunds & Cashback", _I, "Income"),
    SystemCategory("other_income", "Other Income", _I, "Income"),
    # Expense
    SystemCategory("rent", "Rent", _E, "Housing", True),
    SystemCategory("loan_emi", "Loan EMI", _E, "Housing", True),
    SystemCategory("household_help", "Household Help", _E, "Housing", True),
    SystemCategory("groceries", "Groceries", _E, "Food", True),
    SystemCategory("food_delivery", "Food Delivery", _E, "Food"),
    SystemCategory("dining_out", "Dining Out", _E, "Food"),
    SystemCategory("electricity", "Electricity", _E, "Bills & Utilities", True),
    SystemCategory("water_gas", "Water & Gas", _E, "Bills & Utilities", True),
    SystemCategory("mobile_internet", "Mobile & Internet", _E, "Bills & Utilities", True),
    SystemCategory("transport_fuel", "Transport & Fuel", _E, "Transport", True),
    SystemCategory("shopping", "Shopping", _E, "Shopping"),
    SystemCategory("health", "Health & Medical", _E, "Health", True),
    SystemCategory("insurance", "Insurance", _E, "Health", True),
    SystemCategory("education", "Education", _E, "Education", True),
    SystemCategory("entertainment", "Entertainment", _E, "Lifestyle"),
    SystemCategory("subscriptions", "Subscriptions", _E, "Lifestyle"),
    SystemCategory("personal_care", "Personal Care", _E, "Lifestyle"),
    SystemCategory("travel", "Travel", _E, "Lifestyle"),
    SystemCategory("gifts_donations", "Gifts & Donations", _E, "Other"),
    SystemCategory("other_expense", "Other Expense", _E, "Other"),
    # Investment (savings, never consumption)
    SystemCategory("sip_mutual_funds", "SIP / Mutual Funds", _V, "Investments"),
    SystemCategory("stocks", "Stocks", _V, "Investments"),
    SystemCategory("fixed_deposits", "Fixed Deposits", _V, "Investments"),
    SystemCategory("ppf_epf_nps", "PPF / EPF / NPS", _V, "Investments"),
    SystemCategory("gold", "Gold", _V, "Investments"),
    # Transfer (excluded from all totals)
    SystemCategory("self_transfer", "Self Transfer", _T, "Transfers"),
    SystemCategory("credit_card_payment", "Credit Card Bill Payment", _T, "Transfers"),
    # Added by migration 0003 (kept last so this list = 0002's frozen list + 0003's additions)
    SystemCategory("bank_charges", "Fees & Charges", _E, "Other"),
)

SYSTEM_CATEGORIES_BY_SLUG = {c.slug: c for c in SYSTEM_CATEGORIES}
