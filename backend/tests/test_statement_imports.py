"""Run the HTTP routes with real JWT validation and a transactional in-memory test double.

The test double evaluates query parameters and records lock clauses. It never connects to a
database. It does not verify PostgreSQL lock or transaction semantics.
"""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app.api import deps
from app.core.security import create_access_token
from app.db.session import get_db
from app.main import app
from app.models.account import Account
from app.models.enums import TxnSource
from app.models.statement_import import StatementImport
from app.models.transaction import Transaction
from app.schemas import transaction as transaction_schema
from app.services.statement_csv import MAX_FILE_BYTES, parse_statement

URL = "/api/v1/statement-imports"
HEADER = "date,description,debit,credit\n"
ROW = "2026-06-15,Book Shop,500.25,\n"


class MemorySession:
    def __init__(self, store):
        self.store = store
        self.accounts, self.batches, self.transactions = deepcopy(store["data"])

    def scalar(self, statement):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        params = statement.compile().params
        user_id = params["user_id_1"]
        assert ".user_id = " in sql
        if "count(" in sql:
            return sum(b.user_id == user_id and b.confirmed_at is not None for b in self.batches)
        if "FROM accounts" in sql:
            if "FOR UPDATE" in sql:
                self.store["account_locks"] += 1
            return next(
                (
                    row
                    for row in self.accounts
                    if row.user_id == user_id and row.id == params["id_1"]
                ),
                None,
            )
        assert "FROM statement_imports" in sql and "FOR UPDATE" in sql
        return next(
            (row for row in self.batches if row.user_id == user_id and row.id == params["id_1"]),
            None,
        )

    def scalars(self, statement):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        params = statement.compile().params
        assert "statement_imports.user_id = " in sql
        assert "statement_imports.confirmed_at IS NOT NULL" in sql
        batches = [
            row
            for row in self.batches
            if row.user_id == params["user_id_1"] and row.confirmed_at is not None
        ]
        if "file_hash_1" in params:
            return [
                row.accepted_rows
                for row in batches
                if row.file_hash == params["file_hash_1"]
                and row.account_id == params["account_id_1"]
            ]
        batches.sort(key=lambda row: (row.confirmed_at, row.id), reverse=True)
        start = params["param_2"]
        return batches[start : start + params["param_1"]]

    def execute(self, statement):
        sql = str(statement.compile(dialect=postgresql.dialect()))
        params = statement.compile().params
        user_id = params["user_id_1"]
        if sql.startswith("UPDATE"):
            assert "statement_imports.user_id = " in sql
            for row in self.batches:
                if (
                    row.user_id == user_id
                    and row.confirmed_at is None
                    and row.expires_at <= params["expires_at_1"]
                ):
                    row.rows = None
            return
        assert "transactions.user_id = " in sql and "transactions.source !=" in sql
        return [
            (row.txn_date, row.amount, row.description)
            for row in self.transactions
            if row.user_id == user_id
            and row.account_id == params["account_id_1"]
            and row.source != TxnSource.DEMO
        ]

    def add(self, row):
        assert isinstance(row, StatementImport)
        self.batches.append(row)

    def add_all(self, transactions):
        assert all(isinstance(row, Transaction) for row in transactions)
        self.transactions.extend(transactions)

    def commit(self):
        self.store["commit_attempts"] += 1
        if self.store["fail_commit"]:
            raise SQLAlchemyError("fixture sensitive parameter")
        self.store["data"] = deepcopy((self.accounts, self.batches, self.transactions))


@pytest.fixture
def imports(client, monkeypatch):
    monkeypatch.setattr(transaction_schema, "today_ist", lambda: date(2026, 12, 3))
    asha, rohan = uuid4(), uuid4()
    real, foreign, demo, inactive = (uuid4() for _ in range(4))
    store = {
        "data": (
            [
                Account(id=real, user_id=asha, is_active=True, is_demo=False),
                Account(id=foreign, user_id=rohan, is_active=True, is_demo=False),
                Account(id=demo, user_id=asha, is_active=True, is_demo=True),
                Account(id=inactive, user_id=asha, is_active=False, is_demo=False),
            ],
            [],
            [],
        ),
        "fail_commit": False,
        "account_locks": 0,
        "commit_attempts": 0,
    }
    monkeypatch.setattr(deps, "get_active_user", lambda db, uid: SimpleNamespace(id=uid))
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: MemorySession(store))

    def auth(user):
        return {"Authorization": f"Bearer {create_access_token(user)[0]}"}

    return SimpleNamespace(
        client=client,
        store=store,
        asha=auth(asha),
        rohan=auth(rohan),
        user=asha,
        real=real,
        foreign=foreign,
        demo=demo,
        inactive=inactive,
    )


def upload(
    env,
    text=HEADER + ROW,
    *,
    account=None,
    auth=None,
    filename="statement.csv",
    mime="text/csv",
    extra=None,
):
    return env.client.post(
        f"{URL}/preview",
        headers=env.asha if auth is None else auth,
        data={"accountId": str(account or env.real), **(extra or {})},
        files={"file": (filename, text, mime)},
    )


def confirm(env, preview, rows=None, *, auth=None):
    return env.client.post(
        f"{URL}/{preview['importId']}/confirm",
        headers=env.asha if auth is None else auth,
        json={"rows": [{"rowId": "r2"}] if rows is None else rows},
    )


def test_upload_authentication_account_eligibility_and_input_limits(imports):
    env = imports
    assert upload(env, auth={}).status_code == 401
    assert upload(env, account=env.foreign).status_code == 404
    assert upload(env, account=env.demo).status_code == 409
    assert upload(env, account=env.inactive).status_code == 409
    assert upload(env, extra={"userId": str(env.user)}).status_code == 422
    assert upload(env, filename="statement.xls").status_code == 415
    assert upload(env, mime="image/png").status_code == 415
    assert upload(env, b"x" * (MAX_FILE_BYTES + 1)).status_code == 413
    assert upload(env, b"x" * (MAX_FILE_BYTES + 20_000)).status_code == 413
    assert upload(env, "time,description,debit,credit\n" + ROW).status_code == 422
    assert upload(env, b"\xff").status_code == 422
    assert env.store["commit_attempts"] == 0


@pytest.mark.parametrize(
    "row",
    [
        "2026-02-30,Invalid,10,\n",
        "2099-01-01,Future,10,\n",
        "1999-01-01,Old,10,\n",
        "2026-06-15,Fraction,1.001,\n",
        "2026-06-15,Direction,10,20\n",
        "2026-06-15,Sign,-1,\n",
        "2026-06-15,Empty,0,0\n",
        "2026-06-15,Too large,1000000000000,\n",
        "2026-06-15,Missing\n",
    ],
)
def test_bad_rows_are_safe_to_preview(row):
    [result] = parse_statement((HEADER + row).encode())
    assert result.status == "invalid" and result.transaction is None


def test_preview_and_explicit_confirmation_keep_same_file_identical_purchases(imports):
    env = imports
    response = upload(env, HEADER + ROW + ROW)
    assert response.status_code == 201, response.text
    assert response.headers["cache-control"] == "no-store"
    preview = response.json()
    assert preview["counts"] == {
        "total": 2,
        "ready": 2,
        "duplicate": 0,
        "needsReview": 0,
        "invalid": 0,
    }
    assert not env.store["data"][2]
    selected = [{"rowId": "r2"}, {"rowId": "r3"}]
    result = confirm(env, preview, selected)
    assert result.status_code == 200, result.text
    assert result.json()["counts"]["imported"] == 2
    assert [row.source for row in env.store["data"][2]] == [TxnSource.IMPORT] * 2
    assert all(
        row.user_id == env.user and row.account_id == env.real for row in env.store["data"][2]
    )
    assert env.store["data"][1][0].rows is None
    assert env.store["account_locks"] == 1
    assert confirm(env, preview, selected[::-1]).json() == result.json()
    assert confirm(env, preview).status_code == 409
    duplicate = upload(env, HEADER + ROW + ROW).json()
    assert duplicate["counts"]["duplicate"] == 2
    assert confirm(env, duplicate).status_code == 422


def test_confirmation_retry_and_history_use_the_same_utc_timestamps(imports, monkeypatch):
    timezone = ZoneInfo("Asia/Calcutta")
    env = imports
    batch = upload(env).json()
    read_session = MemorySession.__init__

    def read_in_session_timezone(self, store):
        read_session(self, store)
        for record in self.batches:
            record.created_at = record.created_at.astimezone(timezone)
            if record.confirmed_at is not None:
                record.confirmed_at = record.confirmed_at.astimezone(timezone)

    monkeypatch.setattr(MemorySession, "__init__", read_in_session_timezone)
    created = datetime(2026, 12, 3, 1, 2, 3, 123456, tzinfo=UTC)
    confirmed = datetime(2026, 12, 3, 1, 4, 5, 654321, tzinfo=UTC)
    env.store["data"][1][0].created_at = created
    env.store["data"][1][0].expires_at = confirmed + timedelta(hours=1)
    monkeypatch.setattr(
        "app.services.statement_import.datetime",
        SimpleNamespace(now=lambda tz: confirmed.astimezone(tz)),
    )

    response = confirm(env, batch)
    assert response.status_code == 200
    result = response.json()
    assert result["createdAt"] == "2026-12-03T01:02:03.123456Z"
    assert result["confirmedAt"] == "2026-12-03T01:04:05.654321Z"
    assert confirm(env, batch).json() == result
    assert env.client.get(URL, headers=env.asha).json()["items"] == [result]


def test_overlapping_export_requires_explicit_review_and_stale_preview_conflicts(imports):
    env = imports
    first = upload(env).json()
    overlap_csv = HEADER + ROW.replace("Book Shop", "book shop")
    stale = upload(env, overlap_csv).json()
    assert confirm(env, first).status_code == 200
    assert confirm(env, stale).status_code == 409
    review = upload(env, overlap_csv).json()
    assert review["rows"][0]["status"] == "needs_review"
    assert confirm(env, review).status_code == 422
    result = confirm(env, review, [{"rowId": "r2", "txnType": "investment"}])
    assert result.status_code == 200
    assert env.store["data"][2][-1].txn_type == "investment"


def test_partial_confirmation_does_not_mark_other_file_positions_as_replays(imports):
    env = imports
    payload = HEADER + ROW + ROW
    original = upload(env, payload).json()
    assert confirm(env, original).status_code == 200

    repeated = upload(env, payload).json()
    assert [row["status"] for row in repeated["rows"]] == ["duplicate", "needs_review"]
    confirmed = confirm(env, repeated, [{"rowId": "r3", "txnType": "expense"}])
    assert confirmed.json()["counts"] == {
        "total": 2,
        "imported": 1,
        "duplicates": 1,
        "invalid": 0,
        "skipped": 0,
    }
    other_owner = upload(env, payload, account=env.foreign, auth=env.rohan).json()
    assert other_owner["counts"]["ready"] == 2


def test_confirmation_failure_does_not_write_rows_or_complete_history(imports):
    env = imports
    preview = upload(env, HEADER + ROW + ROW).json()
    selected = [{"rowId": "r2"}, {"rowId": "r3"}]
    env.store["fail_commit"] = True
    result = confirm(env, preview, selected)
    assert result.status_code == 503 and "sensitive" not in result.text
    assert not env.store["data"][2] and env.store["data"][1][0].confirmed_at is None
    env.store["fail_commit"] = False
    assert confirm(env, preview, selected).status_code == 200


def test_cross_user_confirm_expiry_and_owner_history(imports):
    env = imports
    expired = upload(env).json()
    env.store["data"][1][0].expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert confirm(env, expired, auth=env.rohan).status_code == 404
    assert confirm(env, expired).status_code == 410
    assert env.store["data"][1][0].rows is None
    preview = upload(env).json()
    assert confirm(env, preview, auth={}).status_code == 401
    assert confirm(env, preview, auth=env.rohan).status_code == 404
    result = confirm(env, preview).json()
    assert env.client.get(URL).status_code == 401
    assert env.client.get(URL, headers=env.rohan).json()["totalItems"] == 0
    history = env.client.get(f"{URL}?pageSize=1", headers=env.asha).json()
    assert history == {
        "items": [result],
        "page": 1,
        "pageSize": 1,
        "totalItems": 1,
        "totalPages": 1,
    }
    assert env.client.get(f"{URL}?userId={env.user}", headers=env.asha).status_code == 422


def test_demo_and_other_account_transactions_do_not_create_review_flags(imports):
    env = imports
    env.store["data"][2].extend(
        Transaction(
            user_id=env.user,
            account_id=account,
            source=source,
            txn_date=date(2026, 6, 15),
            amount=500.25,
            description="Book Shop",
        )
        for account, source in ((env.real, TxnSource.DEMO), (env.demo, TxnSource.MANUAL))
    )
    assert upload(env).json()["rows"][0]["status"] == "ready"
