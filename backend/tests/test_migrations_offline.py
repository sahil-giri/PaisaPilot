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
    without_comments = "\n".join(
        line for line in sql.splitlines() if not line.lstrip().startswith("--")
    )
    return [s.strip() for s in without_comments.split(";") if s.strip()]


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
            mig_tables[name] = cols
        elif stmt.startswith("CREATE") and "INDEX" in stmt.split("ON")[0]:
            mig_other.add(_norm(stmt))

    assert set(mig_tables) == set(model_tables)
    for name in model_tables:
        assert mig_tables[name] == model_tables[name], f"table {name} drifted"
    assert mig_other == model_other


def test_system_categories_seeded_in_migration(migration_sql):
    inserts = [s for s in _statements(migration_sql) if s.startswith("INSERT INTO categories")]
    assert len(inserts) == len(SYSTEM_CATEGORIES) == 32
    joined = "\n".join(inserts)
    for cat in SYSTEM_CATEGORIES:
        assert f"'{cat.slug}'" in joined
        assert str(cat.id) in joined or cat.id.hex in joined


def test_migration_category_list_matches_app():
    path = BACKEND_DIR / "alembic" / "versions" / "0002_financial_data_foundation.py"
    spec = importlib.util.spec_from_file_location("mig0002", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.CATEGORY_NAMESPACE == CATEGORY_NAMESPACE
    frozen = [(s, n, k, g, e) for s, n, k, g, e in mod.SYSTEM_CATEGORIES]
    current = [(c.slug, c.name, c.kind.value, c.group, c.is_essential) for c in SYSTEM_CATEGORIES]
    assert frozen == current


def test_system_category_ids_are_stable():
    salary = next(c for c in SYSTEM_CATEGORIES if c.slug == "salary")
    assert salary.id == uuid.uuid5(CATEGORY_NAMESPACE, "paisapilot:category:salary")
    assert len({c.id for c in SYSTEM_CATEGORIES}) == len(SYSTEM_CATEGORIES)


def test_downgrade_renders(migration_sql):
    cfg = alembic_config(DUMMY_URL)
    buf = io.StringIO()
    cfg.output_buffer = buf
    command.downgrade(cfg, "head:base", sql=True)
    sql = buf.getvalue()
    for table in ("transactions", "accounts", "categories", "budgets", "users"):
        assert f"DROP TABLE {table}" in sql
