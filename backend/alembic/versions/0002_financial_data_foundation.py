"""financial data foundation: profiles, accounts, categories, transactions, recurring
payments, goals, budgets; seed system categories

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of app.models.system_categories at the time of this migration.
# (slug, name, kind, group, is_essential). tests/test_migrations_offline.py checks for drift.
CATEGORY_NAMESPACE = uuid.UUID("5d6c2f1e-8a4b-4c3d-9e7f-1a2b3c4d5e6f")
SYSTEM_CATEGORIES = [
    ("salary", "Salary", "income", "Income", False),
    ("freelance", "Freelance & Business", "income", "Income", False),
    ("interest_dividends", "Interest & Dividends", "income", "Income", False),
    ("refunds_cashback", "Refunds & Cashback", "income", "Income", False),
    ("other_income", "Other Income", "income", "Income", False),
    ("rent", "Rent", "expense", "Housing", True),
    ("loan_emi", "Loan EMI", "expense", "Housing", True),
    ("household_help", "Household Help", "expense", "Housing", True),
    ("groceries", "Groceries", "expense", "Food", True),
    ("food_delivery", "Food Delivery", "expense", "Food", False),
    ("dining_out", "Dining Out", "expense", "Food", False),
    ("electricity", "Electricity", "expense", "Bills & Utilities", True),
    ("water_gas", "Water & Gas", "expense", "Bills & Utilities", True),
    ("mobile_internet", "Mobile & Internet", "expense", "Bills & Utilities", True),
    ("transport_fuel", "Transport & Fuel", "expense", "Transport", True),
    ("shopping", "Shopping", "expense", "Shopping", False),
    ("health", "Health & Medical", "expense", "Health", True),
    ("insurance", "Insurance", "expense", "Health", True),
    ("education", "Education", "expense", "Education", True),
    ("entertainment", "Entertainment", "expense", "Lifestyle", False),
    ("subscriptions", "Subscriptions", "expense", "Lifestyle", False),
    ("personal_care", "Personal Care", "expense", "Lifestyle", False),
    ("travel", "Travel", "expense", "Lifestyle", False),
    ("gifts_donations", "Gifts & Donations", "expense", "Other", False),
    ("other_expense", "Other Expense", "expense", "Other", False),
    ("sip_mutual_funds", "SIP / Mutual Funds", "investment", "Investments", False),
    ("stocks", "Stocks", "investment", "Investments", False),
    ("fixed_deposits", "Fixed Deposits", "investment", "Investments", False),
    ("ppf_epf_nps", "PPF / EPF / NPS", "investment", "Investments", False),
    ("gold", "Gold", "investment", "Investments", False),
    ("self_transfer", "Self Transfer", "transfer", "Transfers", False),
    ("credit_card_payment", "Credit Card Bill Payment", "transfer", "Transfers", False),
]

TXN_TYPES = "'income', 'expense', 'investment', 'transfer'"


def _money(**kw):
    return sa.Numeric(14, 2, asdecimal=True, **kw)


def _id_user_timestamps(table: str):
    return [
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{table}")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f(f"fk_{table}_user_id_users"), ondelete="CASCADE"
        ),
    ]


def _user_index(table: str) -> None:
    op.create_index(op.f(f"ix_{table}_user_id"), table, ["user_id"])


def _check(table: str, name: str, sql: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(sql, name=op.f(f"ck_{table}_{name}"))


def upgrade() -> None:
    # --- financial_profiles -------------------------------------------------------------
    t = "financial_profiles"
    op.create_table(
        t,
        sa.Column("monthly_income", _money()),
        sa.Column("income_type", sa.String(20)),
        sa.Column("dependents", sa.Integer(), server_default="0", nullable=False),
        sa.Column("city_tier", sa.Integer()),
        sa.Column("tax_regime", sa.String(20)),
        sa.Column("risk_appetite", sa.String(20)),
        sa.Column("emergency_fund_target_months", sa.Integer(), server_default="6", nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_id_user_timestamps(t),
        sa.UniqueConstraint("user_id", name=op.f(f"uq_{t}_user_id")),
        _check(t, "monthly_income", "monthly_income IS NULL OR monthly_income >= 0"),
        _check(t, "dependents", "dependents BETWEEN 0 AND 20"),
        _check(t, "city_tier", "city_tier IS NULL OR city_tier BETWEEN 1 AND 3"),
        _check(t, "emergency_fund_target_months", "emergency_fund_target_months BETWEEN 1 AND 24"),
        _check(
            t,
            "income_type",
            "income_type IN ('salaried', 'self_employed', 'business', 'freelance', 'other')",
        ),
        _check(t, "tax_regime", "tax_regime IN ('old', 'new')"),
        _check(t, "risk_appetite", "risk_appetite IN ('low', 'moderate', 'high')"),
    )
    _user_index(t)

    # --- accounts ---------------------------------------------------------------------
    t = "accounts"
    op.create_table(
        t,
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("account_type", sa.String(20), nullable=False),
        sa.Column("institution", sa.String(80)),
        sa.Column("last4", sa.String(4)),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_id_user_timestamps(t),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_accounts_id_user_id")),
        _check(t, "last4", "last4 IS NULL OR last4 ~ '^[0-9]{4}$'"),
        _check(
            t,
            "account_type",
            "account_type IN ('savings', 'current', 'credit_card', 'wallet', 'cash', 'loan', "
            "'investment')",
        ),
    )
    _user_index(t)

    # --- categories (user_id NULL = system category) --------------------------------
    t = "categories"
    op.create_table(
        t,
        sa.Column("user_id", sa.Uuid()),
        sa.Column("slug", sa.String(50), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("group", sa.String(40), nullable=False),
        sa.Column("is_essential", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_categories_user_id_users"), ondelete="CASCADE"
        ),
        sa.UniqueConstraint("user_id", "slug", name=op.f("uq_categories_user_id_slug")),
        _check(t, "kind", f"kind IN ({TXN_TYPES})"),
    )
    _user_index(t)
    op.create_index(
        op.f("uq_categories_system_slug"),
        t,
        ["slug"],
        unique=True,
        postgresql_where=sa.text("user_id IS NULL"),
    )

    # --- recurring_payments -----------------------------------------------------------
    t = "recurring_payments"
    op.create_table(
        t,
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("merchant", sa.String(120)),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("txn_type", sa.String(20), nullable=False),
        sa.Column("amount", _money(), nullable=False),
        sa.Column("frequency", sa.String(20), nullable=False),
        sa.Column("day_of_month", sa.Integer()),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("next_due_date", sa.Date()),
        sa.Column("category_id", sa.Uuid()),
        sa.Column("account_id", sa.Uuid()),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_id_user_timestamps(t),
        sa.UniqueConstraint("id", "user_id", name=op.f("uq_recurring_payments_id_user_id")),
        sa.ForeignKeyConstraint(
            ["account_id", "user_id"],
            ["accounts.id", "accounts.user_id"],
            name=op.f("fk_recurring_payments_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_recurring_payments_category_id_categories"),
            ondelete="SET NULL",
        ),
        _check(t, "amount", "amount > 0"),
        _check(t, "day_of_month", "day_of_month IS NULL OR day_of_month BETWEEN 1 AND 31"),
        _check(t, "end_date", "end_date IS NULL OR end_date >= start_date"),
        _check(
            t,
            "kind",
            "kind IN ('salary', 'rent', 'emi', 'sip', 'bill', 'subscription', 'insurance', "
            "'other')",
        ),
        _check(t, "txn_type", f"txn_type IN ({TXN_TYPES})"),
        _check(t, "frequency", "frequency IN ('weekly', 'monthly', 'quarterly', 'yearly')"),
    )
    _user_index(t)

    # --- transactions -----------------------------------------------------------------
    t = "transactions"
    op.create_table(
        t,
        sa.Column("account_id", sa.Uuid()),
        sa.Column("category_id", sa.Uuid()),
        sa.Column("recurring_payment_id", sa.Uuid()),
        sa.Column("txn_type", sa.String(20), nullable=False),
        sa.Column("amount", _money(), nullable=False),
        sa.Column("txn_date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("merchant", sa.String(120)),
        sa.Column("payment_mode", sa.String(20), nullable=False),
        sa.Column("reference", sa.String(64)),
        sa.Column("notes", sa.String(500)),
        sa.Column("source", sa.String(20), server_default="manual", nullable=False),
        *_id_user_timestamps(t),
        sa.ForeignKeyConstraint(
            ["account_id", "user_id"],
            ["accounts.id", "accounts.user_id"],
            name=op.f("fk_transactions_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["recurring_payment_id", "user_id"],
            ["recurring_payments.id", "recurring_payments.user_id"],
            name=op.f("fk_transactions_recurring_payment_id_recurring_payments"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_transactions_category_id_categories"),
            ondelete="SET NULL",
        ),
        _check(t, "amount", "amount > 0"),
        _check(t, "txn_date", "txn_date >= DATE '2000-01-01'"),
        _check(t, "txn_type", f"txn_type IN ({TXN_TYPES})"),
        _check(
            t,
            "payment_mode",
            "payment_mode IN ('upi', 'debit_card', 'credit_card', 'net_banking', "
            "'bank_transfer', 'cash', 'auto_debit', 'cheque', 'other')",
        ),
        _check(t, "source", "source IN ('manual', 'demo', 'import')"),
    )
    _user_index(t)
    op.create_index(op.f("ix_transactions_user_id_txn_date"), t, ["user_id", "txn_date", "id"])
    op.create_index(op.f("ix_transactions_user_id_category_id"), t, ["user_id", "category_id"])
    op.create_index(op.f("ix_transactions_user_id_merchant"), t, ["user_id", "merchant"])

    # --- financial_goals --------------------------------------------------------------
    t = "financial_goals"
    op.create_table(
        t,
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("goal_type", sa.String(20), nullable=False),
        sa.Column("target_amount", _money(), nullable=False),
        sa.Column("current_amount", _money(), server_default="0", nullable=False),
        sa.Column("target_date", sa.Date()),
        sa.Column("priority", sa.String(20), server_default="medium", nullable=False),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_id_user_timestamps(t),
        _check(t, "target_amount", "target_amount > 0"),
        _check(t, "current_amount", "current_amount >= 0"),
        _check(
            t,
            "goal_type",
            "goal_type IN ('emergency_fund', 'home', 'education', 'retirement', 'vehicle', "
            "'travel', 'wedding', 'other')",
        ),
        _check(t, "priority", "priority IN ('high', 'medium', 'low')"),
        _check(t, "status", "status IN ('active', 'achieved', 'paused')"),
    )
    _user_index(t)

    # --- budgets ----------------------------------------------------------------------
    t = "budgets"
    op.create_table(
        t,
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("limit_amount", _money(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        *_id_user_timestamps(t),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_budgets_category_id_categories"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "user_id", "category_id", "month", name=op.f("uq_budgets_user_category_month")
        ),
        _check(t, "limit_amount", "limit_amount > 0"),
        _check(t, "month", "EXTRACT(DAY FROM month) = 1"),
    )
    _user_index(t)

    # --- seed system categories --------------------------------------------------------
    categories = sa.table(
        "categories",
        sa.column("id", sa.Uuid()),
        sa.column("user_id", sa.Uuid()),
        sa.column("slug", sa.String()),
        sa.column("name", sa.String()),
        sa.column("kind", sa.String()),
        sa.column("group", sa.String()),
        sa.column("is_essential", sa.Boolean()),
    )
    op.bulk_insert(
        categories,
        [
            {
                "id": uuid.uuid5(CATEGORY_NAMESPACE, f"paisapilot:category:{slug}"),
                "user_id": None,
                "slug": slug,
                "name": name,
                "kind": kind,
                "group": group,
                "is_essential": essential,
            }
            for slug, name, kind, group, essential in SYSTEM_CATEGORIES
        ],
        multiinsert=False,
    )


def downgrade() -> None:
    # Reverse dependency order. Drops all Phase 1 financial data.
    for table in (
        "budgets",
        "financial_goals",
        "transactions",
        "recurring_payments",
        "categories",
        "accounts",
        "financial_profiles",
    ):
        op.drop_table(table)
