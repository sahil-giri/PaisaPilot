# PaisaPilot backend architecture

Owner: Madhav (backend). Frontend (Sahil) lives in `frontend/` and talks to the backend only
through the HTTP API documented in [`API_CONTRACT.md`](API_CONTRACT.md).

## Layers

| Layer | Path | Responsibility |
|---|---|---|
| API | `backend/app/api/v1/` | Thin FastAPI routers: parse request, call a service, return a schema |
| Schemas | `backend/app/schemas/` | Pydantic v2 request/response models (the public contract) |
| Services | `backend/app/services/` | Orchestration: load data (user-scoped), call engines, persist results |
| Engines | `backend/app/engines/` | Pure deterministic finance maths: no DB, no network, no LLM |
| Models | `backend/app/models/` | SQLAlchemy 2.0 ORM tables |
| DB | `backend/app/db/` | Engine/session (Neon-tuned), base metadata, user scoping helpers |
| Core | `backend/app/core/` | Settings, security, error envelope, money helpers |
| Migrations | `backend/alembic/` | Schema history; every model change ships with a migration |

## Non-negotiable rules

1. **Money is `Decimal`.** NUMERIC(14,2) in Postgres, `Decimal` in Python, decimal strings in
   JSON. Floats are rejected at the API boundary. Rounding is ROUND_HALF_UP to paise.
2. **Engines are deterministic.** Financial results come only from `app/engines`. The AI
   copilot (Phase 4) calls engines as tools and only explains results; it never computes.
3. **User isolation.** Every user-owned table uses `UserOwnedMixin` and is queried only via
   `app.db.scoping.owned_select` / `get_owned` (or an explicit `user_id` filter). Another
   user's record is reported as 404, never 403. Each user-owned endpoint gets a cross-user test.
4. **Passwords** are hashed with Argon2id (argon2-cffi defaults, RFC 9106) and rehashed on
   login if parameters change. Login errors never reveal whether an email exists.
5. **Secrets** live only in `backend/.env` (gitignored). `.env.example` documents every variable.
6. **Errors** always use the envelope `{"error": {"code", "message", "details"}}`.
7. **Wire format is camelCase; Python is snake_case.** Response schemas extend
   `schemas.common.ApiModel` and request bodies extend `ApiRequest` (camelCase only, unknown
   keys rejected). Query parameters declare a camelCase `alias`, and unknown query parameters
   are rejected (`UNKNOWN_QUERY_PARAMETER`). Money goes out as 2-place strings (`Money`) and
   ratios as 0–1 numbers with ≤ 4 decimals (`Ratio`). `tests/test_api_conventions.py`
   enforces this across the whole OpenAPI schema.
8. **Cross-table references are user-scoped in the database too.** `transactions.account_id`,
   `transactions.recurring_payment_id` and `recurring_payments.account_id` are composite
   foreign keys on `(id, user_id)`, so Postgres rejects a link to another user's row even if
   service code is wrong. Categories may be system rows (`user_id IS NULL`), so their
   visibility is enforced via `scoping.visible_categories_select`.
9. **Enums** are `VARCHAR(20)` + named CHECK constraints (not native PG enums), declared
   identically in models and migrations; `tests/test_migrations_offline.py` compares the two.

## Transaction semantics

Amounts are always positive; `txn_type` gives meaning: `income`, `expense` (consumption incl.
EMIs), `investment` (SIP etc.; savings, never an expense) and `transfer` (own accounts; excluded
from all totals). Definitions of every analytics figure live in `app/engines/analytics.py` and
`docs/API_CONTRACT.md`.

## Demo data

`app/demo/generator.py` is a pure, deterministic generator of fictional data. It is loaded only
through `app/services/demo.py`, which:
- runs only when `ENVIRONMENT=development`
- touches only the caller's rows
- marks every row it inserts (`source='demo'` / `is_demo=true`)
- refuses outright if the user has any non-demo data
- deletes only marked rows, and only on an explicit reset with the confirmation phrase

## Neon connection

- `DATABASE_URL`: pooled endpoint (`-pooler` host) for the app. Prepared statements are
  disabled on pooled hosts (PgBouncer transaction mode). `pool_pre_ping` + 5-minute recycle
  handle Neon compute auto-suspend.
- `DATABASE_URL_DIRECT`: direct endpoint for Alembic migrations (falls back to `DATABASE_URL`).
- `TEST_DATABASE_URL`: separate Neon branch, wiped per test run. Tests refuse to run if it
  matches `DATABASE_URL`.
- `sslmode=require` is enforced for `*.neon.tech` hosts; `postgresql://` URLs are mapped to
  the psycopg 3 driver automatically.

## Testing

- Unit tests: no external services. They also check that every service query filters on
  `user_id` (by compiling the SQL), and that migrations match models (offline DDL comparison).
- Integration tests (`@pytest.mark.integration`): run Alembic `downgrade base` → `upgrade head`
  once per session, then each test runs in a transaction that is rolled back. A test also
  checks the models and migrations agree (autogenerate diff is empty).
- CI (`.github/workflows/backend-ci.yml`) runs ruff and pytest against a Postgres 16 service.

## Roadmap

| Phase | Scope |
|---|---|
| 0 ✅ | Scaffold, config, DB, Alembic, auth, health, CI, docs |
| 1 ✅ | Models for profile/accounts/categories/transactions/recurring/goals/budgets; transactions CRUD; categories and accounts (read); analytics; demo data |
| 1.x ✅ (partial) | Dashboard overview `GET /api/v1/dashboard/overview` (contract v0.3; health score, bills and leaks reported as not yet available) |
| 1.x | Accounts/goals/budgets/profile CRUD, recurring payments CRUD (turns on dashboard bills), custom categories, CSV import |
| 2 | Financial Health Score, Money Leak Detector, Financial Calendar |
| 3 | Forecasting, Stress Testing, Digital Twin / what-if |
| 4 | AI Financial Copilot (Claude API, tool use over engines) |
