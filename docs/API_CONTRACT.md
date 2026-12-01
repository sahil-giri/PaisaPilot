# PaisaPilot API contract

Audience: frontend (Sahil). Status: **Phase 0**. Endpoints marked *planned* are not built yet
and may change; everything else is live and covered by tests.

Live interactive docs: `http://localhost:8000/docs` · OpenAPI JSON: `/openapi.json`
(you can generate TypeScript types from it, e.g. with `openapi-typescript`).

## Conventions

| Topic | Rule |
|---|---|
| Base URL | `http://localhost:8000` in development. Versioned routes live under `/api/v1`. |
| Auth | `Authorization: Bearer <access_token>` from `POST /api/v1/auth/login`. No cookies. |
| Token lifetime | `expires_in` seconds (default 3600). On `401`, send the user to login. No refresh token yet. |
| Money | **Decimal strings** in INR with exactly 2 places: `"12500.00"`. Never JS numbers. Requests may send strings (preferred) or integers; floats are rejected with `422`. No `₹` sign or commas: format for display on the frontend (e.g. `Intl.NumberFormat('en-IN', {style:'currency', currency:'INR'})`). |
| Dates | ISO 8601. Date-times are UTC with offset, e.g. `"2026-12-02T09:30:00Z"`. Dates are `"2026-12-02"`. |
| IDs | UUID strings. |
| Emails | Case-insensitive; returned lower-cased. |
| CORS | Allowed origins come from `CORS_ORIGINS` (defaults: `http://localhost:3000`, `http://localhost:5173`). Tell Madhav if your dev server uses another port. |

### Error envelope

Every error response has this shape:

```json
{ "error": { "code": "INVALID_CREDENTIALS", "message": "Incorrect email or password", "details": null } }
```

For `422 VALIDATION_ERROR`, `details` lists each bad field:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed",
    "details": [
      { "field": "body.password", "message": "String should have at least 8 characters", "type": "string_too_short" }
    ]
  }
}
```

Branch on `error.code`, not on `message` (messages may be reworded).

| Code | Status | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Request body/query failed validation |
| `NOT_AUTHENTICATED` | 401 | Missing, invalid or expired token |
| `INVALID_CREDENTIALS` | 401 | Wrong email or password (deliberately identical for both) |
| `EMAIL_ALREADY_REGISTERED` | 409 | Registration with an existing email |
| `NOT_FOUND` | 404 | Unknown route, or a record that doesn't exist **or belongs to another user** |
| `DATABASE_NOT_CONFIGURED` | 503 | Server has no database configured |
| `DATABASE_UNAVAILABLE` | 503 | Database unreachable |
| `INTERNAL_ERROR` | 500 | Unexpected server error |

---

## Health

### `GET /healthz`
Liveness. No auth, no database.

```json
{ "status": "ok", "version": "0.1.0" }
```

### `GET /readyz`
Readiness: checks the database. `200 {"status":"ok","database":"ok"}` or `503` envelope.

---

## Auth

### `POST /api/v1/auth/register`
Creates an account. Does **not** log in.

Request:
```json
{ "email": "asha@example.in", "password": "Sahi-Password-2026", "full_name": "Asha Iyer" }
```
- `email`: valid email, stored lower-cased.
- `password`: 8–128 characters.
- `full_name`: 1–120 characters (trimmed).

`201 Created`:
```json
{
  "id": "6f1c2a9e-3b7d-4c55-9a0e-2d4b8f1e7c3a",
  "email": "asha@example.in",
  "full_name": "Asha Iyer",
  "created_at": "2026-12-02T09:30:00Z"
}
```
Errors: `409 EMAIL_ALREADY_REGISTERED`, `422 VALIDATION_ERROR`.

### `POST /api/v1/auth/login`
Request:
```json
{ "email": "asha@example.in", "password": "Sahi-Password-2026" }
```
`200 OK`:
```json
{ "access_token": "eyJhbGciOiJIUzI1NiIs...", "token_type": "bearer", "expires_in": 3600 }
```
Errors: `401 INVALID_CREDENTIALS`, `422 VALIDATION_ERROR`.

### `GET /api/v1/auth/me`
Auth required. Returns the current user (same shape as register's response).
Errors: `401 NOT_AUTHENTICATED`.

---

## Planned (not implemented; shapes subject to change)

| Phase | Endpoints |
|---|---|
| 1 | `GET/PUT /profile`, accounts CRUD, `GET /categories`, transactions CRUD + `POST /transactions/import` (CSV), `GET /analytics/summary`, `/analytics/categories`, `/analytics/trends`, `/analytics/cashflow`, `GET /dashboard` |
| 2 | `GET /health-score`, `GET /health-score/history`, `GET /leaks`, `PATCH /leaks/{id}`, `GET /calendar?month=YYYY-MM` + events CRUD |
| 3 | `GET /forecast?months=6`, `GET /stress-test/scenarios`, `POST /stress-test`, `POST /simulations/what-if`, `GET /simulations/{id}` |
| 4 | `POST /copilot/chat`, `GET /copilot/conversations` |

## Changelog

| Date | Change |
|---|---|
| 2026-12-02 | Phase 0: conventions, error envelope, health, register/login/me. |
