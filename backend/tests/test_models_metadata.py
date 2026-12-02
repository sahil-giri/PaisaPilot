"""Structural guarantees of the schema, checked on SQLAlchemy metadata (no database)."""

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Numeric

import app.models  # noqa: F401
from app.db.base import Base
from app.models.mixins import UserOwnedMixin

USER_OWNED_TABLES = {
    "financial_profiles",
    "accounts",
    "transactions",
    "recurring_payments",
    "financial_goals",
    "budgets",
    "statement_imports",
    "ai_conversations",
}
MONEY_COLUMNS = {
    ("financial_profiles", "monthly_income"),
    ("transactions", "amount"),
    ("recurring_payments", "amount"),
    ("financial_goals", "target_amount"),
    ("financial_goals", "current_amount"),
    ("budgets", "limit_amount"),
    # migration 0003
    ("accounts", "current_balance"),
    ("financial_profiles", "low_balance_threshold"),
}


def _owned_mappers():
    return [m for m in Base.registry.mappers if issubclass(m.class_, UserOwnedMixin)]


def test_expected_tables_are_user_owned():
    assert {m.local_table.name for m in _owned_mappers()} == USER_OWNED_TABLES


def test_user_owned_tables_have_required_indexed_cascading_user_id():
    for mapper in _owned_mappers():
        table = mapper.local_table
        col = table.c.user_id
        assert not col.nullable, table.name
        assert any(ix.columns.keys() == ["user_id"] for ix in table.indexes), table.name
        fks = [fk for fk in col.foreign_keys if fk.column.table.name == "users"]
        assert len(fks) == 1 and fks[0].ondelete == "CASCADE", table.name


def test_money_columns_are_numeric_14_2():
    found = set()
    for table in Base.metadata.sorted_tables:
        for col in table.columns:
            if isinstance(col.type, Numeric):
                assert (col.type.precision, col.type.scale) == (14, 2), (table.name, col.name)
                assert col.type.asdecimal
                found.add((table.name, col.name))
    assert found == MONEY_COLUMNS


def _fk(table: str, cols: list[str]) -> ForeignKeyConstraint | None:
    for c in Base.metadata.tables[table].constraints:
        if isinstance(c, ForeignKeyConstraint) and c.column_keys == cols:
            return c
    return None


def test_cross_table_references_are_scoped_to_same_user():
    for table, col, target in [
        ("transactions", "account_id", "accounts"),
        ("transactions", "recurring_payment_id", "recurring_payments"),
        ("recurring_payments", "account_id", "accounts"),
        ("statement_imports", "account_id", "accounts"),
    ]:
        fk = _fk(table, [col, "user_id"])
        assert fk is not None, f"{table}.{col} must be a composite FK with user_id"
        assert fk.referred_table.name == target


def test_positive_amount_checks_exist():
    def checks(table):
        return {
            c.name: str(c.sqltext)
            for c in Base.metadata.tables[table].constraints
            if isinstance(c, CheckConstraint)
        }

    assert checks("transactions")["ck_transactions_amount"] == "amount > 0"
    assert "ck_transactions_txn_type" in checks("transactions")
    assert checks("recurring_payments")["ck_recurring_payments_amount"] == "amount > 0"
    assert checks("budgets")["ck_budgets_limit_amount"] == "limit_amount > 0"
    assert "ck_accounts_last4" in checks("accounts")


def test_0003_constraints_and_index_are_named_and_defined():
    def checks(table):
        return {
            c.name: str(c.sqltext)
            for c in Base.metadata.tables[table].constraints
            if isinstance(c, CheckConstraint)
        }

    assert checks("accounts")["ck_accounts_balance_pair"] == (
        "(current_balance IS NULL) = (balance_as_of IS NULL)"
    )
    assert checks("financial_profiles")["ck_financial_profiles_low_balance_threshold"] == (
        "low_balance_threshold IS NULL OR low_balance_threshold >= 0"
    )
    assert checks("recurring_payments")["ck_recurring_payments_source"] == (
        "source IN ('manual', 'detected')"
    )

    rp = Base.metadata.tables["recurring_payments"]
    assert not rp.c.source.nullable and rp.c.source.server_default.arg == "manual"
    assert rp.c.match_key.nullable and rp.c.match_key.type.length == 160
    (ix,) = [i for i in rp.indexes if i.name == "uq_recurring_payments_user_match_key"]
    assert ix.unique and [c.name for c in ix.columns] == ["user_id", "match_key"]
    assert str(ix.dialect_options["postgresql"]["where"]) == "match_key IS NOT NULL"

    accounts = Base.metadata.tables["accounts"]
    profiles = Base.metadata.tables["financial_profiles"]
    for col in (accounts.c.current_balance, accounts.c.balance_as_of):
        assert col.nullable
    assert profiles.c.low_balance_threshold.nullable


def test_categories_are_not_user_owned_mixin_but_have_nullable_user_id():
    cats = Base.metadata.tables["categories"]
    assert cats.c.user_id.nullable
    assert "uq_categories_system_slug" in {ix.name for ix in cats.indexes}
