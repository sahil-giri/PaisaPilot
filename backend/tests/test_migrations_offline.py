"""Migration checks that need no database.

Renders `alembic upgrade head --sql` (offline mode) and compares the DDL it would run with the
DDL SQLAlchemy generates from the models, so a hand-written migration can't silently drift from
the models. The integration suite additionally runs the real migration and autogenerate diff.
"""

import importlib.util
import io
import re
import uuid
from contextlib import redirect_stdout

import pytest
from alembic import command
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

import app.models  # noqa: F401
from app.db.base import Base
from app.models.system_categories import CATEGORY_NAMESPACE, SYSTEM_CATEGORIES
from tests.conftest import BACKEND_DIR, alembic_config

DUMMY_URL = "postgresql://offline:offline@localhost/offline"


def _offline_sql(revision: str) -> str:
    cfg = alembic_config(DUMMY_URL)
    buf = io.StringIO()
    cfg.output_buffer = buf
    with redirect_stdout(io.StringIO()):
        command.upgrade(cfg, revision, sql=True)
    return buf.getvalue()


def _statements(sql: str) -> list[str]:
    """Split rendered SQL into statements; a `DO $$ ... $$` block (which contains its own
    semicolons) stays one statement."""
    without_comments = "\n".join(
        line for line in sql.splitlines() if not line.lstrip().startswith("--")
    )
    statements, current, in_dollar = [], [], False
    for part in re.split(r"(\$\$|;)", without_comments):
        if part == "$$":
            in_dollar = not in_dollar
            current.append(part)
        elif part == ";" and not in_dollar:
            statements.append("".join(current).strip())
            current = []
        else:
            current.append(part)
    statements.append("".join(current).strip())
    return [s for s in statements if s]


def _normalise_create_table(stmt: str) -> tuple[str, frozenset[str]]:
    """CREATE TABLE -> (table, set of column/constraint lines), ignoring order/whitespace."""
    head, _, body = stmt.partition("(")
    table = head.split()[-1]
    body = body.rsplit(")", 1)[0]
    parts, depth, current = [], 0, ""
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += ch
    parts.append(current)
    return table, frozenset(re.sub(r"\s+", " ", p).strip() for p in parts if p.strip())


def _norm(stmt: str) -> str:
    return re.sub(r"\s+", " ", stmt).strip()


ALTER_ADD = re.compile(r"^ALTER TABLE (\w+) ADD (COLUMN|CONSTRAINT) (.+)$")


def _load_migration(filename: str, name: str):
    spec = importlib.util.spec_from_file_location(
        name, BACKEND_DIR / "alembic" / "versions" / filename
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def migration_sql() -> str:
    return _offline_sql("head")


def test_migration_ddl_matches_models(migration_sql):
    dialect = postgresql.dialect()
    model_tables, model_other = {}, set()
    for table in Base.metadata.sorted_tables:
        name, cols = _normalise_create_table(str(CreateTable(table).compile(dialect=dialect)))
        model_tables[name] = cols
        for ix in table.indexes:
            model_other.add(_norm(str(CreateIndex(ix).compile(dialect=dialect))))

    mig_tables, mig_other = {}, set()
    for stmt in _statements(migration_sql):
        if stmt.startswith("CREATE TABLE") and "alembic_version" not in stmt:
            name, cols = _normalise_create_table(stmt)
            mig_tables[name] = set(cols)
        elif stmt.startswith("CREATE") and "INDEX" in stmt.split("ON")[0]:
            mig_other.add(_norm(stmt))
        elif m := ALTER_ADD.match(_norm(stmt)):
            # Later migrations (0003+) extend tables with ALTER TABLE ... ADD COLUMN/CONSTRAINT;
            # fold those into the table so the result is comparable with the models.
            table, kind, rest = m.groups()
            mig_tables[table].add(rest if kind == "COLUMN" else f"CONSTRAINT {rest}")

    assert set(mig_tables) == set(model_tables)
    for name in model_tables:
        assert mig_tables[name] == model_tables[name], f"table {name} drifted"
    assert mig_other == model_other


def test_system_categories_seeded_in_migration(migration_sql):
    inserts = [s for s in _statements(migration_sql) if s.startswith("INSERT INTO categories")]
    # 32 from 0002 + bank_charges from 0003, each inserted exactly once
    assert len(inserts) == len(SYSTEM_CATEGORIES) == 33
    joined = "\n".join(inserts)
    for cat in SYSTEM_CATEGORIES:
        assert joined.count(f"'{cat.slug}'") == 1
        assert str(cat.id) in joined or cat.id.hex in joined


def test_migration_category_lists_match_app():
    mig0002 = _load_migration("0002_financial_data_foundation.py", "mig0002")
    mig0003 = _load_migration("0003_phase2_foundations.py", "mig0003")
    assert mig0002.CATEGORY_NAMESPACE == mig0003.CATEGORY_NAMESPACE == CATEGORY_NAMESPACE
    frozen = [*mig0002.SYSTEM_CATEGORIES, *mig0003.SYSTEM_CATEGORIES]
    current = [(c.slug, c.name, c.kind.value, c.group, c.is_essential) for c in SYSTEM_CATEGORIES]
    assert [tuple(row) for row in frozen] == current


def test_bank_charges_category_has_fixed_id():
    mig0003 = _load_migration("0003_phase2_foundations.py", "mig0003")
    bank = next(c for c in SYSTEM_CATEGORIES if c.slug == "bank_charges")
    expected = uuid.uuid5(CATEGORY_NAMESPACE, "paisapilot:category:bank_charges")
    assert bank.id == mig0003.BANK_CHARGES_ID == expected
    assert (bank.name, bank.kind.value, bank.group, bank.is_essential) == (
        "Fees & Charges",
        "expense",
        "Other",
        False,
    )


def test_0003_upgrade_names_constraints_and_partial_index():
    sql = _norm(_offline_sql("0002:0003"))
    for expected in (
        "ALTER TABLE accounts ADD COLUMN current_balance NUMERIC(14, 2)",
        "ALTER TABLE accounts ADD COLUMN balance_as_of DATE",
        "ALTER TABLE accounts ADD CONSTRAINT ck_accounts_balance_pair "
        "CHECK ((current_balance IS NULL) = (balance_as_of IS NULL))",
        "ALTER TABLE financial_profiles ADD COLUMN low_balance_threshold NUMERIC(14, 2)",
        "ALTER TABLE financial_profiles ADD CONSTRAINT ck_financial_profiles_low_balance_threshold "
        "CHECK (low_balance_threshold IS NULL OR low_balance_threshold >= 0)",
        "ALTER TABLE recurring_payments ADD COLUMN source VARCHAR(20) DEFAULT 'manual' NOT NULL",
        "ALTER TABLE recurring_payments ADD CONSTRAINT ck_recurring_payments_source "
        "CHECK (source IN ('manual', 'detected'))",
        "ALTER TABLE recurring_payments ADD COLUMN match_key VARCHAR(160)",
        "CREATE UNIQUE INDEX uq_recurring_payments_user_match_key ON recurring_payments "
        "(user_id, match_key) WHERE match_key IS NOT NULL",
        "UPDATE alembic_version SET version_num='0003' WHERE alembic_version.version_num = '0002'",
    ):
        assert expected in sql, expected


def test_system_category_ids_are_stable():
    salary = next(c for c in SYSTEM_CATEGORIES if c.slug == "salary")
    assert salary.id == uuid.uuid5(CATEGORY_NAMESPACE, "paisapilot:category:salary")
    assert len({c.id for c in SYSTEM_CATEGORIES}) == len(SYSTEM_CATEGORIES)


def _offline_downgrade_sql(revision_range: str) -> str:
    cfg = alembic_config(DUMMY_URL)
    buf = io.StringIO()
    cfg.output_buffer = buf
    with redirect_stdout(io.StringIO()):
        command.downgrade(cfg, revision_range, sql=True)
    return buf.getvalue()


def test_downgrade_renders(migration_sql):
    sql = _offline_downgrade_sql("head:base")
    for table in ("transactions", "accounts", "categories", "budgets", "users"):
        assert f"DROP TABLE {table}" in sql


# ---------- migration 0003: downgrade safety ------------------------------------------

BANK_ID = str(uuid.uuid5(CATEGORY_NAMESPACE, "paisapilot:category:bank_charges"))
VERSION_UPDATE = re.compile(r"^UPDATE alembic_version SET version_num='\w+' WHERE")
# The six protected conditions, exactly (table, WHERE clause)
PROTECTED_CONDITIONS = {
    ("transactions", f"category_id = '{BANK_ID}'"),
    ("budgets", f"category_id = '{BANK_ID}'"),
    ("recurring_payments", f"category_id = '{BANK_ID}'"),
    ("accounts", "current_balance IS NOT NULL"),
    ("financial_profiles", "low_balance_threshold IS NOT NULL"),
    ("recurring_payments", "source = 'detected' OR match_key IS NOT NULL"),
}
LOCK_ORDER = (
    "categories",
    "accounts",
    "financial_profiles",
    "recurring_payments",
    "transactions",
    "budgets",
)


def _executable(sql: str) -> list[str]:
    """Statements of one migration step, without the BEGIN/COMMIT wrapper."""
    return [_norm(s) for s in _statements(sql) if s not in ("BEGIN", "COMMIT")]


@pytest.fixture(scope="module")
def downgrade_0003() -> list[str]:
    return _executable(_offline_downgrade_sql("0003:0002"))


@pytest.fixture(scope="module")
def upgrade_0003() -> list[str]:
    return _executable(_offline_sql("0002:0003"))


def test_0003_safety_block_is_the_first_executable_downgrade_statement(downgrade_0003):
    assert downgrade_0003[0].startswith("DO $$"), downgrade_0003[0][:80]
    assert sum(s.startswith("DO $$") for s in downgrade_0003) == 1
    assert VERSION_UPDATE.match(downgrade_0003[-1])  # the version only changes last


def test_0003_safety_block_locks_then_checks_all_six_conditions(downgrade_0003):
    guard = downgrade_0003[0]
    # 1. lock timeout, then one LOCK of every affected table in the fixed order
    lock_stmt = f"LOCK TABLE {', '.join(LOCK_ORDER)} IN SHARE ROW EXCLUSIVE MODE"
    timeout_at = guard.index("PERFORM set_config('lock_timeout', '10s', true)")
    lock_at = guard.index(lock_stmt)
    checks = list(re.finditer(r"SELECT count\(\*\) INTO (\w+) FROM (\w+) WHERE (.+?);", guard))
    assert timeout_at < lock_at < checks[0].start(), "locks must be taken before the checks"
    # 2. exactly the six protected conditions, each into its own counter
    assert {(m.group(2), m.group(3)) for m in checks} == PROTECTED_CONDITIONS
    assert len(checks) == 6
    counters = [m.group(1) for m in checks]
    assert len(set(counters)) == 6
    # 3. the refusal fires if ANY counter is above zero, after all six checks
    condition = re.search(r"IF (.+?) > 0 THEN", guard).group(1)
    assert sorted(v.strip() for v in condition.split("+")) == sorted(counters)
    assert checks[-1].end() < guard.index("RAISE EXCEPTION")
    # every table the checks read, and every table the downgrade changes (taken from the
    # rendered SQL), is locked, and the lock order is the migration's own fixed order
    changed = {
        m.group(1)
        for s in downgrade_0003[1:]
        if (m := re.match(r"^(?:ALTER TABLE|DELETE FROM) (\w+) ", s))
    }
    assert changed == {"accounts", "financial_profiles", "recurring_payments", "categories"}
    assert {m.group(2) for m in checks} | changed <= set(LOCK_ORDER)
    mig0003 = _load_migration("0003_phase2_foundations.py", "mig0003")
    assert tuple(mig0003.LOCKED_TABLES) == LOCK_ORDER


def _objects(statements: list[str], direction: str) -> set[tuple[str, ...]]:
    """Schema objects/rows a migration step adds (up) or removes (down). Fails on anything
    unexpected, so the comparison cannot silently skip a statement."""
    found: set[tuple[str, ...]] = set()
    for s in statements:
        if VERSION_UPDATE.match(s) or (direction == "down" and s.startswith("DO $$")):
            continue
        patterns = {
            "up": [
                (r"^ALTER TABLE (\w+) ADD COLUMN (\w+) ", "column"),
                (r"^ALTER TABLE (\w+) ADD CONSTRAINT (\w+) ", "constraint"),
                (r"^CREATE UNIQUE INDEX (\w+) ON (\w+) ", "index"),
                (r"^INSERT INTO (categories) .* VALUES \('([0-9a-f-]{36})'", "row"),
            ],
            "down": [
                (r"^ALTER TABLE (\w+) DROP COLUMN (\w+)$", "column"),
                (r"^ALTER TABLE (\w+) DROP CONSTRAINT (\w+)$", "constraint"),
                (r"^DROP INDEX (\w+)$", "index"),
                (
                    r"^DELETE FROM (categories) WHERE id = '([0-9a-f-]{36})' AND user_id IS NULL$",
                    "row",
                ),
            ],
        }[direction]
        for pattern, kind in patterns:
            if m := re.match(pattern, s):
                a, b = m.groups() if kind != "index" else (m.group(1), "")
                found.add((kind, a, b) if kind != "index" else (kind, a))
                break
        else:
            raise AssertionError(f"unexpected {direction}grade statement: {s[:100]}")
    return found


def test_0003_downgrade_removes_exactly_what_upgrade_added(upgrade_0003, downgrade_0003):
    added = _objects(upgrade_0003, "up")
    removed = _objects(downgrade_0003, "down")
    assert added == removed
    assert added == {
        ("column", "accounts", "current_balance"),
        ("column", "accounts", "balance_as_of"),
        ("constraint", "accounts", "ck_accounts_balance_pair"),
        ("column", "financial_profiles", "low_balance_threshold"),
        ("constraint", "financial_profiles", "ck_financial_profiles_low_balance_threshold"),
        ("column", "recurring_payments", "source"),
        ("constraint", "recurring_payments", "ck_recurring_payments_source"),
        ("column", "recurring_payments", "match_key"),
        ("index", "uq_recurring_payments_user_match_key"),
        ("row", "categories", BANK_ID),
    }


def test_0003_refusal_message_uses_contract_wording_and_is_sent_verbatim():
    from sqlalchemy import text

    mig0003 = _load_migration("0003_phase2_foundations.py", "mig0003")
    guard = mig0003._DOWNGRADE_GUARD
    for label in (
        "'Refusing to downgrade 0003: it would destroy user data ('",
        "'transactions using bank_charges: '",
        "', budgets using bank_charges: '",
        "', recurring payments using bank_charges: '",
        "', accounts with balances: '",
        "', profiles with a low-balance threshold: '",
        "', detected or matched recurring payments: '",
        "'). Remove or migrate this data deliberately first. No changes were made.'",
    ):
        assert label in guard, label
    # SQLAlchemy must not see any ':name' bind parameter, and psycopg no '%' placeholder,
    # so the SQL reaches PostgreSQL exactly as written.
    clause = text(guard)
    assert clause._bindparams == {}
    assert str(clause.compile()) == guard
    assert "%" not in guard
