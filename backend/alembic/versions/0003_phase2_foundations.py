"""phase 2 foundations: account balance snapshots, low-balance threshold, recurring payment
source/match key, bank_charges system category

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02

Additive only. The downgrade refuses (and changes nothing) if it would destroy user data; see
`_DOWNGRADE_GUARD` below. Production is never downgraded.
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Frozen copy of the category this migration adds (must match app.models.system_categories;
# tests/test_migrations_offline.py checks for drift).
CATEGORY_NAMESPACE = uuid.UUID("5d6c2f1e-8a4b-4c3d-9e7f-1a2b3c4d5e6f")
SYSTEM_CATEGORIES = [
    ("bank_charges", "Fees & Charges", "expense", "Other", False),
]
BANK_CHARGES_ID = uuid.uuid5(CATEGORY_NAMESPACE, "paisapilot:category:bank_charges")

# Tables locked before the checks, in a fixed parent-to-child order along the foreign keys
# (categories and accounts are referenced by the others). One LOCK statement acquires them in
# this order.
LOCKED_TABLES = (
    "categories",
    "accounts",
    "financial_profiles",
    "recurring_payments",
    "transactions",
    "budgets",
)

# The FIRST executable statement of the downgrade, inside Alembic's single migration
# transaction, before any DDL or deletion:
#
# 1. Lock every affected table in SHARE ROW EXCLUSIVE mode. That mode conflicts with ROW
#    EXCLUSIVE, which every INSERT, UPDATE and DELETE takes, so no other session can add,
#    change or remove rows in these tables until this transaction commits or rolls back. The
#    checks below therefore stay true until the destructive statements run. Plain SELECTs
#    (ACCESS SHARE) and foreign-key checks (ROW SHARE) are not blocked. The mode also
#    conflicts with itself, so two downgrades cannot interleave. Cascades triggered by our own
#    DELETE run in this transaction and need no further table locks.
# 2. lock_timeout (transaction-local) bounds the wait for those locks. If another session
#    holds a conflicting lock for too long, or PostgreSQL detects a deadlock, this transaction
#    is aborted and rolled back: nothing changes.
# 3. Check the six protected conditions. If any data exists, RAISE: the whole migration
#    transaction rolls back and the schema, data and alembic_version are left exactly as they
#    were. Only table names and counts appear in the message, never data.
#
# The SQL contains no '%' and no ':name' (a colon is always followed by a space), so
# SQLAlchemy's text() and the psycopg driver pass it to PostgreSQL verbatim, online and
# offline (--sql).
_DOWNGRADE_GUARD = f"""
DO $$
DECLARE
    n_transactions bigint;
    n_budgets bigint;
    n_recurring_bank_charges bigint;
    n_account_balances bigint;
    n_low_balance_thresholds bigint;
    n_recurring_detected bigint;
BEGIN
    PERFORM set_config('lock_timeout', '10s', true);
    LOCK TABLE {", ".join(LOCKED_TABLES)} IN SHARE ROW EXCLUSIVE MODE;

    SELECT count(*) INTO n_transactions FROM transactions
        WHERE category_id = '{BANK_CHARGES_ID}';
    SELECT count(*) INTO n_budgets FROM budgets
        WHERE category_id = '{BANK_CHARGES_ID}';
    SELECT count(*) INTO n_recurring_bank_charges FROM recurring_payments
        WHERE category_id = '{BANK_CHARGES_ID}';
    SELECT count(*) INTO n_account_balances FROM accounts
        WHERE current_balance IS NOT NULL;
    SELECT count(*) INTO n_low_balance_thresholds FROM financial_profiles
        WHERE low_balance_threshold IS NOT NULL;
    SELECT count(*) INTO n_recurring_detected FROM recurring_payments
        WHERE source = 'detected' OR match_key IS NOT NULL;
    IF n_transactions + n_budgets + n_recurring_bank_charges + n_account_balances
       + n_low_balance_thresholds + n_recurring_detected > 0 THEN
        RAISE EXCEPTION USING MESSAGE =
            'Refusing to downgrade 0003: it would destroy user data ('
            || 'transactions using bank_charges: ' || n_transactions
            || ', budgets using bank_charges: ' || n_budgets
            || ', recurring payments using bank_charges: ' || n_recurring_bank_charges
            || ', accounts with balances: ' || n_account_balances
            || ', profiles with a low-balance threshold: ' || n_low_balance_thresholds
            || ', detected or matched recurring payments: ' || n_recurring_detected
            || '). Remove or migrate this data deliberately first. No changes were made.';
    END IF;
END
$$
"""  # noqa: S608  (only the constant BANK_CHARGES_ID is interpolated)


def upgrade() -> None:
    # --- accounts: user-entered balance snapshot ----------------------------------------
    op.add_column("accounts", sa.Column("current_balance", sa.Numeric(14, 2, asdecimal=True)))
    op.add_column("accounts", sa.Column("balance_as_of", sa.Date()))
    op.create_check_constraint(
        op.f("ck_accounts_balance_pair"),
        "accounts",
        "(current_balance IS NULL) = (balance_as_of IS NULL)",
    )

    # --- financial_profiles: low-balance threshold --------------------------------------
    op.add_column(
        "financial_profiles",
        sa.Column("low_balance_threshold", sa.Numeric(14, 2, asdecimal=True)),
    )
    op.create_check_constraint(
        op.f("ck_financial_profiles_low_balance_threshold"),
        "financial_profiles",
        "low_balance_threshold IS NULL OR low_balance_threshold >= 0",
    )

    # --- recurring_payments: source and match key ---------------------------------------
    op.add_column(
        "recurring_payments",
        sa.Column("source", sa.String(20), server_default="manual", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_recurring_payments_source"),
        "recurring_payments",
        "source IN ('manual', 'detected')",
    )
    op.add_column("recurring_payments", sa.Column("match_key", sa.String(160)))
    op.create_index(
        op.f("uq_recurring_payments_user_match_key"),
        "recurring_payments",
        ["user_id", "match_key"],
        unique=True,
        postgresql_where=sa.text("match_key IS NOT NULL"),
    )

    # --- seed the bank_charges system category ------------------------------------------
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
    # 1. Lock the affected tables, then run the six safety checks: refuse (and roll back
    #    everything) if user data would be lost. Always the first statement.
    op.execute(_DOWNGRADE_GUARD)

    # 2. Only reached when nothing references bank_charges and no 0003 column holds data.
    op.execute(
        f"DELETE FROM categories WHERE id = '{BANK_CHARGES_ID}' AND user_id IS NULL"  # noqa: S608
    )
    op.drop_index(op.f("uq_recurring_payments_user_match_key"), table_name="recurring_payments")
    op.drop_constraint(op.f("ck_recurring_payments_source"), "recurring_payments", type_="check")
    op.drop_column("recurring_payments", "match_key")
    op.drop_column("recurring_payments", "source")
    op.drop_constraint(
        op.f("ck_financial_profiles_low_balance_threshold"), "financial_profiles", type_="check"
    )
    op.drop_column("financial_profiles", "low_balance_threshold")
    op.drop_constraint(op.f("ck_accounts_balance_pair"), "accounts", type_="check")
    op.drop_column("accounts", "balance_as_of")
    op.drop_column("accounts", "current_balance")
