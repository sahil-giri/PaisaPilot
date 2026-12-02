# PaisaPilot backend

FastAPI + SQLAlchemy 2.0 + Pydantic v2 + Alembic, on Neon PostgreSQL.

- API contract for the frontend: [`../docs/API_CONTRACT.md`](../docs/API_CONTRACT.md)
- Architecture and conventions: [`../docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md)
- Interactive docs when running: http://localhost:8000/docs

## Setup (Windows PowerShell, from `backend/`)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env   # then fill in the Neon URLs and JWT_SECRET_KEY
```

Generate a JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

## Database (Neon)

1. In Neon, create a project with a database named `paisapilot`.
2. Copy the **pooled** connection string (host contains `-pooler`) into `DATABASE_URL`.
3. Copy the **direct** connection string into `DATABASE_URL_DIRECT` (used by migrations).
4. Create a branch named `test` and put its connection string in `TEST_DATABASE_URL`.
   The test suite wipes and re-migrates that database on every run.

Apply migrations:

```powershell
alembic upgrade head
```

Create a new migration after changing models:

```powershell
alembic revision --autogenerate -m "describe change"
```

Always read the generated file before applying it.

## Run

```powershell
uvicorn app.main:app --reload
```

## Demo data (development only)

Needs `ENVIRONMENT=development` and a database. Register a fresh user first, then either call
`POST /api/v1/dev/demo-data` as that user, or:

```powershell
python -m app.demo.seed --email demo@paisapilot.local
```

Add `--reset` to replace previously loaded demo data. You'll be asked to type `RESET DEMO DATA`.
Accounts containing any real data are refused, and only demo-marked rows are ever deleted.

Financial reports and lists use only demo rows while the signed-in user has no real financial records. As soon as any real record exists, they use only real rows, even if the requested date range contains no real activity. Manual and imported transactions both count as real. The existing demo rows stay in place, and a demo-only account remains available for demonstrations. A user with no financial records sees empty results.

Regenerate the response examples in `docs/API_CONTRACT.md` (no database needed):

```powershell
python -m scripts.contract_examples
```

## Test and lint

```powershell
pytest
```

```powershell
ruff check .; ruff format --check .
```

Integration tests (marker `integration`) are skipped when `TEST_DATABASE_URL` is unset.
To run only the unit tests: `pytest -m "not integration"`.
