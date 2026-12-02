# PaisaPilot API contract v0.5

Audience: Sahil (frontend) and Madhav (backend). **v0.5 is the document version.** Existing
routes keep the `/api/v1` prefix and their current response shapes, including dashboard
`algorithmVersion: "dashboard-1.1"`. CSV statement import has a backend implementation.
Stress Test and Digital Twin are implemented as read-only calculation endpoints.
Frontend migration notes: [`FRONTEND_INTEGRATION.md`](FRONTEND_INTEGRATION.md).

Live interactive docs: `http://localhost:8000/docs` · OpenAPI JSON: `/openapi.json`
(you can generate TypeScript types from it, e.g. with `openapi-typescript`).

> Examples illustrate the wire format. Some figures come from earlier demo fixtures pinned
> to 2 Dec 2026. Report dates and fixture balances can produce different figures.

## Implementation status

The test column identifies coverage in the repository. Batch 1.1 previously reported 783
offline backend tests and two frontend HTTP/browser tests passing. This documentation pass
did not rerun tests. Targeted Batch 3 and Batch 4 verification passed on a disposable
local PostgreSQL 17 database at Alembic revision `0004`. Production was not tested.
The other PostgreSQL entries below identify test files; they do not report passing runs.

| Status | Exact methods and paths | Test coverage |
|---|---|---|
| Implemented | `POST /api/v1/auth/register`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me` | Offline JWT and HTTP coverage in `test_security.py`, `test_authenticated_dashboard.py`; PostgreSQL cases in `test_auth_integration.py` |
| Implemented | `GET /api/v1/accounts`, `POST /api/v1/accounts`, `PATCH /api/v1/accounts/{account_id}`, `GET /api/v1/profile`, `PUT /api/v1/profile` | Offline in `test_accounts_unit.py`, `test_profile_unit.py`, `test_financial_scope.py`; PostgreSQL cases in `test_m0_integration.py` |
| Implemented | `GET /api/v1/transactions`, `POST /api/v1/transactions`, `GET /api/v1/transactions/{txn_id}`, `PATCH /api/v1/transactions/{txn_id}`, `DELETE /api/v1/transactions/{txn_id}`, `GET /api/v1/categories` | Offline in `test_transactions_unit.py`, `test_financial_scope.py`; PostgreSQL CRUD and isolation cases in `test_transactions_integration.py` |
| Implemented | `GET /api/v1/dashboard/overview` | Offline in `test_dashboard_api_unit.py`, `test_dashboard_v04_unit.py`, `test_authenticated_dashboard.py`, `test_financial_scope.py`; PostgreSQL cases in `test_dashboard_integration.py` |
| Implemented | `GET /api/v1/analytics/summary`, `GET /api/v1/analytics/categories`, `GET /api/v1/analytics/trends` | Offline in `test_analytics_api_unit.py` and `test_financial_scope.py`; PostgreSQL cases in `test_analytics_integration.py` |
| Implemented | `GET /api/v1/insights/leaks` plus `GET /api/v1/insights/spending`, `GET /api/v1/insights/alerts`, `GET /api/v1/insights/summary` | Offline in `test_insights_api_unit.py`, `test_insights_engine.py`, `test_financial_scope.py`; PostgreSQL cases in `test_m2_m3_integration.py` |
| Implemented | `GET /api/v1/forecast`, `GET /api/v1/forecast/cashflow`, `GET /api/v1/health-score` | Offline in `test_forecast_health_api_unit.py`, `test_forecast_engine.py`, `test_financial_scope.py`; PostgreSQL cases in `test_m4_m5_integration.py` |
| Implemented; requires revision `0004` | `POST /api/v1/statement-imports/preview`, `POST /api/v1/statement-imports/{import_id}/confirm`, `GET /api/v1/statement-imports` | Offline HTTP and service coverage in `test_statement_imports.py`. All eight targeted PostgreSQL scenarios passed, including concurrent confirmation and atomic rollback. See [CSV statement import](#csv-statement-import). |
| Implemented | `POST /api/v1/stress-test`, `POST /api/v1/stress-test/compare`, `POST /api/v1/simulations/what-if` | Offline engine, HTTP, ownership and forecast parity tests. Concurrent-write snapshot verification passed on local PostgreSQL in READ ONLY REPEATABLE READ. |

**Known PostgreSQL test discrepancies from source inspection.** The mixed-account PATCH
test in `test_m0_integration.py` expects a demo account to remain editable after a real account
exists. The current service returns `404 ACCOUNT_NOT_FOUND` for the hidden demo account.
## Sahil's integration handoff

1. Keep the existing Next.js sign-in, server-side bearer client and private page flow. The
   dashboard, account list and profile read already use live routes.
2. Wire account creation and edits, then transaction list/create/edit/delete. Use
   `GET /api/v1/categories` for compatible categories and `GET /api/v1/accounts` for visible
   accounts. Use a real account for new manual transactions. Treat `204` as an empty response.
3. Wire Analytics, Money Leaks, and Forecast from the implemented routes above. Use the
   dashboard availability reasons, show possible duplicate charges separately, and handle
   a missing cash-flow balance as a setup state.
4. Wire CSV preview, confirmation and history through authenticated Next.js server requests
   after migration `0004` is approved and applied to a development database. Start with fresh
   accounts for real-data trials. Same-account demo-to-real onboarding has the profile and
   budget conflicts described below. Stress Test and Digital Twin contracts are documented
   below. Their frontend integration is outside Batch 4 backend work.

## Conventions

| Topic | Rule |
|---|---|
| Base URL | `http://localhost:8000/api/v1` in development (`/healthz` and `/readyz` are at the root). |
| **Key style** | **camelCase** for every JSON key in requests and responses (`txnType`, `totalItems`) and for every query parameter (`?dateFrom=…&pageSize=…`). Request bodies with snake_case keys are rejected with `422`. |
| Unknown inputs | Unknown body keys → `422 VALIDATION_ERROR`. Unknown query parameters → `422 UNKNOWN_QUERY_PARAMETER` (so a typo can never silently return the wrong data). |
| Auth | FastAPI reads `Authorization: Bearer <accessToken>` from `POST /api/v1/auth/login`. The Next.js server keeps the token in an `HttpOnly` session cookie and forwards it. Registration, login, and root health checks are public. Financial routes require the token. |
| Token lifetime | `expiresIn` seconds (default 3600). On `401`, send the user to login. No refresh token yet. |
| **Money** | **Decimal strings** in INR with exactly 2 places: `"12500.00"`. Never JS numbers. Requests may send strings (preferred) or integers; floats are rejected with `422`. No `₹` sign or commas. For display: `new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'}).format(Number(amount))` is fine; **don't do arithmetic** on `Number(amount)` (ask the backend for totals). |
| **Ratios** | **JSON numbers from 0 to 1** with at most 4 decimals: `0.2856` means 28.56 %. Used for `savingsRate` and `share`. Display with `(ratio * 100).toFixed(1) + "%"`. `savingsRate` is `null` when there is no income and is **negative when spending exceeds income** (e.g. `-0.3`); it never exceeds 1. `share` is always 0–1. Each share is rounded to 4 decimals, so the shares in one response sum to **approximately 1** and may differ slightly because of rounding. |
| Transaction amounts | Always **positive**. Direction comes from `txnType`. |
| Dates | ISO 8601. Dates `"2026-12-02"`; months `"2026-12"`; timestamps UTC `"2026-12-02T09:30:00Z"`. "Today" and "current month" are computed in **India Standard Time**. |
| IDs | UUID strings. |
| Enum values | snake_case strings, unchanged (`"food_delivery"`, `"credit_card"`, `"bank_transfer"`). They are values, not keys. |
| Lists | Non-paginated lists are wrapped: `{"items": [...]}`. Paginated lists add `page`, `pageSize`, `totalItems`, `totalPages`. |
| Emails | Case-insensitive; returned lower-cased. |
| CORS | Allowed origins come from `CORS_ORIGINS` (defaults: `http://localhost:3000`, `http://localhost:5173`). |

### Transaction types

| `txnType` | Meaning | Counted as |
|---|---|---|
| `income` | Salary, freelance, interest, refunds | Income |
| `expense` | Consumption, **including loan EMIs** | Expenses |
| `investment` | SIP, stocks, FD, PPF/EPF/NPS, gold | Savings (**never** an expense) |
| `transfer` | Between your own accounts, e.g. paying the credit-card bill | **Excluded** from income, expenses and savings |

A transaction's category must have the same `kind` as its `txnType` (an `expense` can't use
the `salary` category).

### Payment modes

`upi`, `debit_card`, `credit_card`, `net_banking`, `bank_transfer` (NEFT/IMPS/RTGS), `cash`,
`auto_debit` (NACH/e-mandate), `cheque`, `other`.

### Error envelope

Every error response has this shape (note: **not** FastAPI's default `{"detail": …}`):

```json
{ "error": { "code": "INVALID_CREDENTIALS", "message": "Incorrect email or password", "details": null } }
```

For `422 VALIDATION_ERROR`, `details` lists each bad field using its camelCase path:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request validation failed",
    "details": [
      { "field": "body.amount", "message": "Value error, money must be a decimal string like \"12500.00\", not a float", "type": "value_error" },
      { "field": "body.txnDate", "message": "Field required", "type": "missing" }
    ]
  }
}
```

For `422 UNKNOWN_QUERY_PARAMETER`, `details` lists what was rejected and what is accepted:

```json
{
  "error": {
    "code": "UNKNOWN_QUERY_PARAMETER",
    "message": "Unknown query parameter(s): date_from",
    "details": { "unknown": ["date_from"], "allowed": ["accountId", "categoryId", "dateFrom", "dateTo", "page", "pageSize", "search", "txnType"] }
  }
}
```

Branch on `error.code`, not on `message` (messages may be reworded).

**Endpoint defaults.** For the existing `/api/v1` routes covered here, send query parameters
and request bodies only where the endpoint section lists them. A malformed typed input can
produce `422 VALIDATION_ERROR`; unknown query parameters produce
`422 UNKNOWN_QUERY_PARAMETER`. Private endpoints can return `401 NOT_AUTHENTICATED`;
database-backed endpoints can return `503 DATABASE_NOT_CONFIGURED` even where OpenAPI
omits it. `GET /readyz` maps probe failures to `503 DATABASE_UNAVAILABLE`; other unhandled
failures, including unhandled database connection errors, use `500 INTERNAL_ERROR`.
The endpoint sections describe additional errors.

| Code | Status | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Request body/query failed validation (see `details`) |
| `UNKNOWN_QUERY_PARAMETER` | 422 | A query parameter the endpoint doesn't accept (often a snake_case name) |
| `NOT_AUTHENTICATED` | 401 | Missing, invalid or expired token |
| `INVALID_CREDENTIALS` | 401 | Wrong email or password (deliberately identical for both) |
| `EMAIL_ALREADY_REGISTERED` | 409 | Registration with an existing email |
| `DEMO_PROFILE_EXISTS` | 409 | Real-mode profile save conflicts with the preserved demo profile |
| `NOT_FOUND` | 404 | Unknown route |
| `TRANSACTION_NOT_FOUND` | 404 | No such transaction **for this user** (another user's ID looks identical to a missing one) |
| `CATEGORY_NOT_FOUND` | 404 | `categoryId` is neither a system category nor one of yours |
| `ACCOUNT_NOT_FOUND` | 404 | `accountId` (or the account in `PATCH /accounts/{id}`) is not one of your accounts |
| `CATEGORY_TYPE_MISMATCH` | 422 | Category `kind` doesn't match `txnType`; `details` has both |
| `NEGATIVE_BALANCE_NOT_ALLOWED` | 422 | A negative `currentBalance` on an account that is not `credit_card` or `loan`; `details` has `accountType` and `currentBalance` |
| `INVALID_DATE_RANGE` | 422 | `dateFrom` is after `dateTo` |
| `DATE_RANGE_TOO_LARGE` | 422 | Analytics range longer than 731 days |
| `INVALID_MONTH` | 422 | `endMonth` / `month` is malformed or out of range (in the future for analytics and insights; more than 12 months ahead for budgets) |
| `BUDGET_NOT_FOUND` | 404 | No such budget **for this user** |
| `BUDGET_ALREADY_EXISTS` | 409 | That category already has a budget for that month; `details.budgetId` when known |
| `CATEGORY_NOT_EXPENSE` | 422 | Budgets can only be set for expense categories |
| `CONFIRMATION_REQUIRED` | 422 | Demo reset without the exact confirmation phrase |
| `DEMO_DATA_EXISTS` | 409 | Demo data already loaded; reset needed |
| `USER_HAS_REAL_DATA` | 409 | Demo data refused because the account has real data |
| `RECURRING_NOT_FOUND` | 404 | No such recurring payment **for this user** |
| `CANDIDATE_NOT_FOUND` | 404 | `matchKey` is not one of your current recurring-payment candidates |
| `RECURRING_ALREADY_TRACKED` | 409 | The same payment (same type and merchant, amount within 15%, same schedule, compatible account) is already tracked; `details.recurringPaymentId` when known |
| `DATA_CONFLICT` | 409 | The data changed while saving (e.g. a referenced category or account was deleted meanwhile); reload and retry |
| `BALANCE_REQUIRED` | 422 | Cash-flow projection needs at least one liquid account with a current balance |
| `INVALID_SCHEDULE` | 422 | `endDate` before `startDate`, or `dayOfMonth` sent for a weekly payment |
| `DATABASE_NOT_CONFIGURED` | 503 | Server has no database configured |
| `DATABASE_UNAVAILABLE` | 503 | The readiness probe could not reach the database |
| `INTERNAL_ERROR` | 500 | Unexpected server error |

---

## Ownership and demo versus real data

FastAPI verifies the JWT and resolves its subject to an active user. For every private
endpoint, the authenticated user supplies ownership. Request bodies never supply an owner or
reporting mode. Resource IDs select only eligible rows belonging to that user. A lookup for a
missing, foreign, or hidden record returns the route's usual `404`; list filters can return
empty results. Category lookup includes shared system categories and the user's own categories.

Financial reads use one dataset across dashboard, transaction list/detail, accounts, profile,
analytics, Money Leaks, forecast, health, budgets and recurring reports. Any owned real
transaction (`manual` or `import`), account, profile, budget, goal or recurring payment switches
the selected dataset to real. Otherwise demo rows are visible. The check spans all dates, so no
matching real activity returns empty results rather than substituting demo rows. If every real
record is removed, existing demo rows can become visible again. There is no persisted mode
switch. Demo loading and confirmed resets remain development-only and are refused if real
records exist. Demo account edits are available while that account is visible.

In mixed mode, the one-profile-per-user rule can return `409 DEMO_PROFILE_EXISTS` on a real
profile save. A preserved demo budget can still occupy its category/month key and cause
`409 BUDGET_ALREADY_EXISTS`. The forecast uses the selected dataset's balances and profile
or its existing defaults where inputs are missing.

---

## Health

### `GET /healthz`
Liveness. No auth, no database. `200 {"status": "ok", "version": "0.1.0"}`

### `GET /readyz`
Readiness: checks the database. `200 {"status": "ok", "database": "ok"}` or a `503` envelope.

---

## Auth

### `POST /api/v1/auth/register`
Public. Creates a user with a server-generated ID. Call login separately.

```json
{ "email": "asha@example.in", "password": "Sahi-Password-2026", "fullName": "Asha Iyer" }
```
- `email`: valid email, stored lower-cased. `password`: 8–128 characters. `fullName`: 1–120 characters (trimmed).

`201 Created`:
```json
{
  "id": "6f1c2a9e-3b7d-4c55-9a0e-2d4b8f1e7c3a",
  "email": "asha@example.in",
  "fullName": "Asha Iyer",
  "createdAt": "2026-12-02T09:30:00Z"
}
```
Errors: `409 EMAIL_ALREADY_REGISTERED`, `422 VALIDATION_ERROR`.

### `POST /api/v1/auth/login`
Public. Accepts a valid email and a password of 1–128 characters. The token identifies the
matching active user.
```json
{ "email": "asha@example.in", "password": "Sahi-Password-2026" }
```
`200 OK`:
```json
{ "accessToken": "eyJhbGciOiJIUzI1NiIs...", "tokenType": "bearer", "expiresIn": 3600 }
```
Errors: `401 INVALID_CREDENTIALS`, `422 VALIDATION_ERROR`.

### `GET /api/v1/auth/me`
Bearer required. `200` returns the current user (same shape as register's response).
Errors: `401 NOT_AUTHENTICATED` for a missing, invalid or expired token or inactive user.
The frontend signs out by clearing its cookie in a Next.js Server Action. FastAPI has no
logout or refresh route, and a previously issued access token expires at its original deadline.

---

## Categories

### `GET /api/v1/categories`
System categories plus the user's own custom categories (none can be created yet). Optional
`?kind=income|expense|investment|transfer`. Ordered by kind (income, expense, investment,
transfer), then group, then name.

`200 OK` (abridged):
```json
{
  "items": [
    {
      "id": "b03a13c8-dabc-5809-9685-ae9a4ac38cc9",
      "slug": "salary",
      "name": "Salary",
      "kind": "income",
      "group": "Income",
      "isEssential": false,
      "isSystem": true
    },
    {
      "id": "fb4946a6-9612-5b42-8af1-d5b1fa0562ae",
      "slug": "groceries",
      "name": "Groceries",
      "kind": "expense",
      "group": "Food",
      "isEssential": true,
      "isSystem": true
    }
  ]
}
```

System category IDs are **fixed in every environment**, so you may hard-code them (e.g. for
icons). Prefer looking them up by `slug`. There are **33** system categories; `bank_charges`
(Fees & Charges: bank fees, card annual fees, late-payment and other charges) was added by
migration `0003` in Phase 2 M0.

| slug | name | kind | group | id |
|---|---|---|---|---|
| `salary` | Salary | income | Income | `b03a13c8-dabc-5809-9685-ae9a4ac38cc9` |
| `freelance` | Freelance & Business | income | Income | `4824b582-0a74-5c66-9a34-6f8fc911fb6d` |
| `interest_dividends` | Interest & Dividends | income | Income | `d66027ec-c3ed-568f-89fb-c7e4ea7b9b67` |
| `refunds_cashback` | Refunds & Cashback | income | Income | `14b74f1b-0c94-5b66-ad24-d348df48c1dd` |
| `other_income` | Other Income | income | Income | `fee47629-bcb0-5000-98f1-aefa013f51f9` |
| `rent` | Rent | expense | Housing | `5b89fc46-14ab-5d1c-970c-cd038454597b` |
| `loan_emi` | Loan EMI | expense | Housing | `498d397d-1efb-5ecd-bd88-4edb899dbc19` |
| `household_help` | Household Help | expense | Housing | `69b409f8-8ec3-5a4c-8343-b75bb19166e1` |
| `groceries` | Groceries | expense | Food | `fb4946a6-9612-5b42-8af1-d5b1fa0562ae` |
| `food_delivery` | Food Delivery | expense | Food | `a207ac7c-dfc4-57e8-9305-fa5b91341086` |
| `dining_out` | Dining Out | expense | Food | `5e0ea12e-ec2e-58cf-8eeb-d6b5892f310d` |
| `electricity` | Electricity | expense | Bills & Utilities | `745012c2-d8da-5fcc-bad4-e00ae3e2bfbd` |
| `water_gas` | Water & Gas | expense | Bills & Utilities | `998d000a-468f-58b7-9b3c-c7bcf31b83fd` |
| `mobile_internet` | Mobile & Internet | expense | Bills & Utilities | `8e372439-3b20-5563-a3ec-8aec7a8fb028` |
| `transport_fuel` | Transport & Fuel | expense | Transport | `3855f891-475c-5e7c-bde5-c4f284f83de2` |
| `shopping` | Shopping | expense | Shopping | `c45dc568-65c6-57de-aa11-1a99fdcde58f` |
| `health` | Health & Medical | expense | Health | `103dd513-0f84-5c88-9bc1-5ad2c8af4bfd` |
| `insurance` | Insurance | expense | Health | `9da0dc0e-b2a8-5d0d-9d9b-333990e91324` |
| `education` | Education | expense | Education | `f5a098ba-c9cb-5d15-83d1-a5b98a104d5e` |
| `entertainment` | Entertainment | expense | Lifestyle | `11b67b9b-dda1-5faf-bc2e-f9f120480a84` |
| `subscriptions` | Subscriptions | expense | Lifestyle | `049970b5-de95-5840-8836-aaab2a181fb7` |
| `personal_care` | Personal Care | expense | Lifestyle | `89811df2-f266-5b13-8e94-9f26d6fca2de` |
| `travel` | Travel | expense | Lifestyle | `8798766b-9417-5097-8e07-79e3aa7ea020` |
| `bank_charges` | Fees & Charges | expense | Other | `2053047c-b3bf-55b7-98c0-cd7c6babcba2` |
| `gifts_donations` | Gifts & Donations | expense | Other | `447db02f-916a-5061-a82b-47f9eccd20d4` |
| `other_expense` | Other Expense | expense | Other | `b1c9ee01-acab-5f32-90dd-86389391ff23` |
| `sip_mutual_funds` | SIP / Mutual Funds | investment | Investments | `a17d2e90-0b47-5d20-8a2f-9e2c8c0a10ec` |
| `stocks` | Stocks | investment | Investments | `1f1378d0-d351-53d4-b6fd-3806a3347e4b` |
| `fixed_deposits` | Fixed Deposits | investment | Investments | `66243f25-004b-548c-81c4-87a538822c39` |
| `ppf_epf_nps` | PPF / EPF / NPS | investment | Investments | `bad15fe1-d35c-5e00-b123-3c8523990812` |
| `gold` | Gold | investment | Investments | `e2e0cc7e-1c87-5922-b5ea-f90079ed2f88` |
| `self_transfer` | Self Transfer | transfer | Transfers | `2f0723e2-362d-502a-a12d-0a8e0ec7dc94` |
| `credit_card_payment` | Credit Card Bill Payment | transfer | Transfers | `098eea0e-46f5-5d4a-ac32-19360fdc951e` |

## Accounts

All account endpoints require `Authorization: Bearer <accessToken>` and only ever see the
caller's own accounts. Only the last 4 digits of any account or card number are accepted or
stored.

### Account object

| Field | Type | Notes |
|---|---|---|
| `id` | UUID string | |
| `name` | string | 1–80 characters |
| `accountType` | enum | `savings`, `current`, `credit_card`, `wallet`, `cash`, `loan`, `investment` |
| `institution` | string or `null` | Up to 80 characters |
| `last4` | string or `null` | Exactly 4 digits, e.g. `"4821"` |
| `isActive` | boolean | |
| `currentBalance` | money string or `null` | **Added in M0.** A balance the user entered, not a live bank balance. Signed (see below). |
| `balanceAsOf` | date or `null` | **Added in M0.** The date `currentBalance` was correct. `currentBalance` and `balanceAsOf` are always both set or both `null`. |

The first six fields are unchanged from Phase 1 and keep their order; the two balance fields are
appended. `isDemo` and `userId` are never returned.

**Balance sign convention.** A balance is what the user *has*:
- `savings`, `current`, `wallet`, `cash` and `investment` accounts: `0.00` or positive. A
  negative value is rejected with `422 NEGATIVE_BALANCE_NOT_ALLOWED`.
- `credit_card` and `loan` accounts: amounts owed are **negative**, e.g. card dues of
  ₹12,345.67 are `"-12345.67"`. Zero and positive values are also allowed.

**Stale balances.** Balances are snapshots; always show `balanceAsOf` next to the amount
(e.g. "₹84,250.00 as of 1 Dec 2026") and let the user update it.

### `GET /api/v1/accounts`
The user's accounts, ordered by name, then `id`. Accounts without a balance have
`currentBalance: null` and `balanceAsOf: null`.

`200 OK`:
```json
{
  "items": [
    {
      "id": "e7a1c0de-5b2f-4c1a-9d3e-8f6a2b4c1d90",
      "name": "Rewards Credit Card",
      "accountType": "credit_card",
      "institution": "Demo Bank",
      "last4": "9017",
      "isActive": true,
      "currentBalance": null,
      "balanceAsOf": null
    },
    {
      "id": "97042c7d-b8e9-5e18-acf9-7050be5300a0",
      "name": "Salary Account",
      "accountType": "savings",
      "institution": "Demo Bank",
      "last4": "4821",
      "isActive": true,
      "currentBalance": null,
      "balanceAsOf": null
    }
  ]
}
```
Errors: `401 NOT_AUTHENTICATED`, `422 UNKNOWN_QUERY_PARAMETER` (this endpoint takes no query
parameters).

### `POST /api/v1/accounts`
Creates an account for the caller. Accounts created through the API are always real data
(never demo data).

```json
{
  "name": "HDFC Salary Account",
  "accountType": "savings",
  "institution": "HDFC Bank",
  "last4": "4821",
  "currentBalance": "84250.00",
  "balanceAsOf": "2026-12-01"
}
```

| Field | Required | Rules |
|---|---|---|
| `name` | yes | Trimmed; 1–80 characters |
| `accountType` | yes | One of the 7 values above |
| `institution` | no (default `null`) | Trimmed; up to 80 characters; an empty or blank string is stored as `null` |
| `last4` | no (default `null`) | A string of exactly 4 digits (`^[0-9]{4}$`); full numbers and JSON numbers are rejected |
| `isActive` | no (default `true`) | JSON `true` or `false` only (not `"true"` or `1`) |
| `currentBalance` | no (default `null`) | Money string (or integer), 2 decimal places at most, at most 12 digits before the point; may be negative only for `credit_card` and `loan` |
| `balanceAsOf` | no (default `null`) | `YYYY-MM-DD`, from `2000-01-01` to **today in India time** (not in the future) |

**Balance pair rule:** send `currentBalance` and `balanceAsOf` together (both values, or both
`null`), or leave both out. Sending only one, or one value with the other `null`, is a
`422 VALIDATION_ERROR`.

Unknown keys (including `isDemo`, `userId`, `id` and snake_case keys) are rejected with `422`.

`201 Created`: the account object.
```json
{
  "id": "c3b1f2a4-5d6e-4f70-8a9b-0c1d2e3f4a5b",
  "name": "HDFC Salary Account",
  "accountType": "savings",
  "institution": "HDFC Bank",
  "last4": "4821",
  "isActive": true,
  "currentBalance": "84250.00",
  "balanceAsOf": "2026-12-01"
}
```

### `PATCH /api/v1/accounts/{account_id}`
Partial update of one of the caller's accounts. **Only the fields you send change**; everything
else keeps its stored value, so you can rename an account or deactivate it without resending
the balance.

```json
{ "currentBalance": "84250.00", "balanceAsOf": "2026-12-02" }
```

- Same field rules as `POST`, but every field is optional.
- `name`, `accountType` and `isActive` can't be set to `null`. `institution` and `last4` can be
  sent as `null` to clear them.
- **Balance pair rule:** as for `POST`. To clear a balance, send
  `{"currentBalance": null, "balanceAsOf": null}`.
- **The negative-balance rule is checked on the account as it would be after the update.**
  For example, changing a credit card with balance `"-5000.00"` to `"savings"` is rejected
  unless the same request also sets a non-negative balance or clears it. When a request is
  rejected, nothing is changed.
- `{}` is accepted and returns the account unchanged.
- Two updates of the same account at the same time are applied one after the other, and each is
  validated against the latest saved account.

`200 OK`: the updated account object.

The path parameter is a UUID. `404 ACCOUNT_NOT_FOUND` also covers a hidden demo account
after the owner moves to real mode.

### Account errors (`POST` and `PATCH`)

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | Missing, invalid or expired token |
| 404 | `ACCOUNT_NOT_FOUND` | `PATCH` only: no such account for this user |
| 422 | `VALIDATION_ERROR` | A field rule or the balance pair rule failed; also a malformed `{id}` |
| 422 | `NEGATIVE_BALANCE_NOT_ALLOWED` | Negative balance on a type other than `credit_card` / `loan` |
| 422 | `UNKNOWN_QUERY_PARAMETER` | Any query parameter is sent |
| 503 | `DATABASE_NOT_CONFIGURED` | No database configured |

Examples (real responses):
```json
{ "error": { "code": "VALIDATION_ERROR", "message": "Request validation failed", "details": [
  { "field": "body", "message": "Value error, currentBalance and balanceAsOf must be provided together", "type": "value_error" } ] } }
```
```json
{ "error": { "code": "VALIDATION_ERROR", "message": "Request validation failed", "details": [
  { "field": "body.balanceAsOf", "message": "Value error, balanceAsOf cannot be in the future (India time)", "type": "value_error" } ] } }
```
```json
{ "error": { "code": "VALIDATION_ERROR", "message": "Request validation failed", "details": [
  { "field": "body", "message": "Value error, name cannot be null", "type": "value_error" } ] } }
```
```json
{ "error": { "code": "NEGATIVE_BALANCE_NOT_ALLOWED", "message": "Only credit_card and loan accounts can have a negative balance",
  "details": { "accountType": "wallet", "currentBalance": "-250.00" } } }
```
```json
{ "error": { "code": "ACCOUNT_NOT_FOUND", "message": "Account not found", "details": null } }
```

Rules that involve more than one field (the balance pair rule, `null` for `name` /
`accountType` / `isActive`) report `"field": "body"`.

---

## Profile

One financial profile per user. Later Phase 2 features use it (for example the emergency-fund
target and the low-balance warning threshold). Both endpoints require
`Authorization: Bearer <accessToken>` and only read or write the caller's own profile.

### Profile object

| Field | Type | Default | Rules (in `PUT`) |
|---|---|---|---|
| `exists` | boolean | `false` | Response only. Whether a profile exists in the selected dataset. |
| `monthlyIncome` | money string or `null` | `null` | Non-negative |
| `incomeType` | enum or `null` | `null` | `salaried`, `self_employed`, `business`, `freelance`, `other` |
| `dependents` | integer | `0` | JSON integer 0–20 (not `"2"`, not `true`) |
| `cityTier` | integer or `null` | `null` | JSON integer 1–3 |
| `taxRegime` | enum or `null` | `null` | `old`, `new` |
| `riskAppetite` | enum or `null` | `null` | `low`, `moderate`, `high` |
| `emergencyFundTargetMonths` | integer | `6` | JSON integer 1–24 |
| `lowBalanceThreshold` | money string or `null` | `null` | Non-negative. `null` means "use the default threshold" |
| `createdAt` | timestamp or `null` | `null` | Response only |
| `updatedAt` | timestamp or `null` | `null` | Response only |

Money fields follow the usual rules: 2-place strings (integers accepted, floats rejected), at
most 12 digits before the point.

### `GET /api/v1/profile`
On success, `200`. If there is no profile in the selected dataset, this returns defaults with
`exists: false` and `null` timestamps. This also applies when a demo profile is hidden in real mode.

```json
{
  "exists": false,
  "monthlyIncome": null,
  "incomeType": null,
  "dependents": 0,
  "cityTier": null,
  "taxRegime": null,
  "riskAppetite": null,
  "emergencyFundTargetMonths": 6,
  "lowBalanceThreshold": null,
  "createdAt": null,
  "updatedAt": null
}
```

### `PUT /api/v1/profile`

A demo-only user's existing demo profile can be updated and remains demo. In real mode,
a preserved demo profile blocks this save with `409 DEMO_PROFILE_EXISTS`; the existing
profile remains unchanged.
Creates or **replaces** the whole profile. Any field left out takes its default (the values
`GET` shows before the first save), so send the complete profile every time, typically the
values from `GET` with the user's edits applied. A JSON body is required; `{}` resets every field
to its default.

```json
{
  "monthlyIncome": "120000.00",
  "incomeType": "salaried",
  "dependents": 1,
  "cityTier": 1,
  "taxRegime": "new",
  "riskAppetite": "moderate",
  "emergencyFundTargetMonths": 6,
  "lowBalanceThreshold": "10000.00"
}
```

`201 Created` the first time, `200 OK` afterwards (same body shape):
```json
{
  "exists": true,
  "monthlyIncome": "120000.00",
  "incomeType": "salaried",
  "dependents": 1,
  "cityTier": 1,
  "taxRegime": "new",
  "riskAppetite": "moderate",
  "emergencyFundTargetMonths": 6,
  "lowBalanceThreshold": "10000.00",
  "createdAt": "2026-12-02T09:30:00Z",
  "updatedAt": "2026-12-02T09:30:00Z"
}
```
`createdAt` never changes after the first save; `updatedAt` changes on every `PUT`. If two first
saves arrive at the same moment, one gets `201`, the other `200`, and the user still has exactly
one profile.

Errors:

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | Missing, invalid or expired token |
| 422 | `VALIDATION_ERROR` | A field rule failed, an unknown key (e.g. `userId`, `isDemo`, snake_case), or no body |
| 422 | `UNKNOWN_QUERY_PARAMETER` | Any query parameter is sent |
| 503 | `DATABASE_NOT_CONFIGURED` | No database configured |

```json
{ "error": { "code": "VALIDATION_ERROR", "message": "Request validation failed", "details": [
  { "field": "body.dependents", "message": "Input should be a valid integer", "type": "int_type" },
  { "field": "body.cityTier", "message": "Input should be less than or equal to 3", "type": "less_than_equal" } ] } }
```

---

## Transactions

### Transaction object

```json
{
  "id": "a9591678-d7d3-5cb3-9099-72f3f74a7f7f",
  "txnType": "expense",
  "amount": "735.78",
  "txnDate": "2026-06-05",
  "description": "Swiggy order",
  "merchant": "Swiggy",
  "category": {
    "id": "a207ac7c-dfc4-57e8-9305-fa5b91341086",
    "slug": "food_delivery",
    "name": "Food Delivery",
    "kind": "expense",
    "group": "Food"
  },
  "accountId": "97042c7d-b8e9-5e18-acf9-7050be5300a0",
  "paymentMode": "upi",
  "reference": null,
  "notes": null,
  "source": "manual",
  "recurringPaymentId": null,
  "createdAt": "2026-11-15T09:30:00Z",
  "updatedAt": "2026-11-15T09:30:00Z"
}
```
- `category` is `null` when uncategorised. `accountId` may be `null`.
- `source`: `manual` (created via API), `demo` (demo data), `import` (reserved for CSV import).
- `recurringPaymentId` links demo/recurring items (rent, EMI, SIP…); not settable via the API yet.

### `POST /api/v1/transactions`

| Field | Required | Rules |
|---|---|---|
| `txnType` | yes | `income` \| `expense` \| `investment` \| `transfer` |
| `amount` | yes | Decimal string > 0, max 2 decimals, max 12 integer digits |
| `txnDate` | yes | `YYYY-MM-DD`, from `2000-01-01` up to today (IST); no future dates |
| `description` | yes | 1–255 chars (trimmed) |
| `paymentMode` | yes | see [Payment modes](#payment-modes) |
| `merchant` | no | ≤ 120 chars; blank → `null` |
| `categoryId` | no | System category or your own; `kind` must equal `txnType` |
| `accountId` | no | One of your real accounts. Demo accounts cannot be used for new manual transactions. |
| `reference` | no | ≤ 64 chars, e.g. UPI reference number |
| `notes` | no | ≤ 500 chars |

Request:
```json
{
  "txnType": "expense",
  "amount": "735.78",
  "txnDate": "2026-06-05",
  "description": "Swiggy order",
  "merchant": "Swiggy",
  "paymentMode": "upi",
  "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086",
  "accountId": "97042c7d-b8e9-5e18-acf9-7050be5300a0"
}
```
`201 Created`: the [transaction object](#transaction-object).

Errors:
- `404` with `CATEGORY_NOT_FOUND` or `ACCOUNT_NOT_FOUND`.
- `422` with `VALIDATION_ERROR` or `CATEGORY_TYPE_MISMATCH`. Example of the latter:
  ```json
  {
    "error": {
      "code": "CATEGORY_TYPE_MISMATCH",
      "message": "Category 'Salary' is for income transactions, not expense",
      "details": { "categoryKind": "income", "txnType": "expense" }
    }
  }
  ```

### `GET /api/v1/transactions`
Newest first (`txnDate` desc, then creation time desc), stable across pages.

| Query param | Default | Notes |
|---|---|---|
| `page` | `1` | 1-based, max 10000 |
| `pageSize` | `20` | 1–100 |
| `dateFrom`, `dateTo` | none | Inclusive `YYYY-MM-DD`. `dateFrom > dateTo` → `422 INVALID_DATE_RANGE` |
| `categoryId` | none | Repeat for several: `?categoryId=…&categoryId=…` (matches any) |
| `txnType` | none | One type |
| `accountId` | none | One account |
| `search` | none | 1–100 chars; case-insensitive match on description or merchant |

Example: `GET /api/v1/transactions?dateFrom=2026-11-01&dateTo=2026-11-30&txnType=expense&pageSize=2`

`200 OK`:
```json
{
  "items": [ { "…": "transaction object" }, { "…": "transaction object" } ],
  "page": 1,
  "pageSize": 2,
  "totalItems": 27,
  "totalPages": 14
}
```
A page past the end returns `"items": []` with the same totals. With no matches,
`totalItems` and `totalPages` are `0`.

### `GET /api/v1/transactions/{txn_id}`
`200` with the transaction object, or `404 TRANSACTION_NOT_FOUND`.

### `PATCH /api/v1/transactions/{txn_id}`
Partial update: send only fields to change. Same rules as create. `merchant`, `categoryId`,
`accountId`, `reference` and `notes` can be cleared with `null`; the other fields cannot be
`null`. Category/type consistency is checked on the **result**, so changing `txnType` usually
needs a matching `categoryId` (or `null`) in the same request.
When changing `accountId`, the chosen account must belong to the caller and match the
existing transaction's dataset.

```json
{ "amount": "700.50", "notes": "split with Rohan", "categoryId": null }
```
`200` with the updated object. Errors: `404 TRANSACTION_NOT_FOUND | CATEGORY_NOT_FOUND |
ACCOUNT_NOT_FOUND`, `422 VALIDATION_ERROR | CATEGORY_TYPE_MISMATCH`.

### `DELETE /api/v1/transactions/{txn_id}`
`204 No Content` (empty body), or `404 TRANSACTION_NOT_FOUND`. Deletion is permanent.

---

## Analytics

All figures are computed by deterministic Python code with `Decimal`; no AI is involved.

| Figure | Definition |
|---|---|
| `totalIncome` | Sum of `income` |
| `totalExpenses` | Sum of `expense` (consumption incl. EMIs) |
| `totalInvestments` | Sum of `investment` (SIP etc.); not an expense |
| `totalTransfers` | Sum of `transfer`; shown for transparency, excluded from everything else |
| `netSavings` | `totalIncome − totalExpenses` |
| `netCashFlow` | `totalIncome − totalExpenses − totalInvestments` (cash left after investing) |
| `savingsRate` | Ratio `netSavings ÷ totalIncome`, rounded half-up to 4 decimals; `null` if income is 0; negative when overspending; never above 1 |
| `share` | Ratio of a category's total to the total for that `txnType`; 0–1; rounded to 4 decimals, so shares sum to approximately 1 (small rounding differences are possible) |

Period defaults for `summary` and `categories`: no dates → 1st of the current month (IST) to
today; only `dateTo` → 1st of that month to `dateTo`; only `dateFrom` → `dateFrom` to today.
Maximum range 731 days.

### `GET /api/v1/analytics/summary`
Query: `dateFrom`, `dateTo`, `merchantLimit` (1–20, default 5).
`topMerchants` ranks **expense** transactions by merchant (case/space-insensitive grouping),
by total spent, then count, then name.

`GET /api/v1/analytics/summary?dateFrom=2026-11-01&dateTo=2026-11-30` (demo data):
```json
{
  "period": { "dateFrom": "2026-11-01", "dateTo": "2026-11-30" },
  "currency": "INR",
  "totalIncome": "120000.00",
  "totalExpenses": "85732.47",
  "totalInvestments": "15000.00",
  "totalTransfers": "18424.11",
  "netSavings": "34267.53",
  "netCashFlow": "19267.53",
  "savingsRate": 0.2856,
  "transactionCount": 30,
  "topMerchants": [
    { "merchant": "Demo Bank Home Loan", "totalSpent": "32500.00", "transactionCount": 1 },
    { "merchant": "Landlord (R. Kumar)", "totalSpent": "28000.00", "transactionCount": 1 },
    { "merchant": "Blinkit", "totalSpent": "5873.44", "transactionCount": 2 },
    { "merchant": "Myntra", "totalSpent": "4639.00", "transactionCount": 2 },
    { "merchant": "Reliance Fresh", "totalSpent": "2995.73", "transactionCount": 1 }
  ],
  "algorithmVersion": "1.1"
}
```
`savingsRate` 0.2856 = ₹34,267.53 ÷ ₹1,20,000. The ₹18,424.11 credit-card bill payment (a
transfer) and the ₹15,000 SIP are **not** in `totalExpenses`.

### `GET /api/v1/analytics/categories`
Query: `dateFrom`, `dateTo`, `txnType` (default `expense`).
Items are ordered by total desc. `share` values are rounded to 4 decimals and sum to
**approximately 1**; small rounding differences are possible. For charts that must fill 100%,
scale by the actual sum of the shares. Uncategorised transactions appear as
`{"categoryId": null, "slug": "uncategorised", "name": "Uncategorised", ...}`.

`GET /api/v1/analytics/categories?dateFrom=2026-11-01&dateTo=2026-11-30` (demo data):
```json
{
  "period": { "dateFrom": "2026-11-01", "dateTo": "2026-11-30" },
  "currency": "INR",
  "txnType": "expense",
  "total": "85732.47",
  "items": [
    { "categoryId": "498d397d-1efb-5ecd-bd88-4edb899dbc19", "slug": "loan_emi", "name": "Loan EMI", "group": "Housing", "total": "32500.00", "transactionCount": 1, "share": 0.3791 },
    { "categoryId": "5b89fc46-14ab-5d1c-970c-cd038454597b", "slug": "rent", "name": "Rent", "group": "Housing", "total": "28000.00", "transactionCount": 1, "share": 0.3266 },
    { "categoryId": "fb4946a6-9612-5b42-8af1-d5b1fa0562ae", "slug": "groceries", "name": "Groceries", "group": "Food", "total": "11059.86", "transactionCount": 4, "share": 0.129 },
    { "categoryId": "c45dc568-65c6-57de-aa11-1a99fdcde58f", "slug": "shopping", "name": "Shopping", "group": "Shopping", "total": "4639.00", "transactionCount": 2, "share": 0.0541 },
    { "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086", "slug": "food_delivery", "name": "Food Delivery", "group": "Food", "total": "3501.61", "transactionCount": 6, "share": 0.0408 },
    { "categoryId": "745012c2-d8da-5fcc-bad4-e00ae3e2bfbd", "slug": "electricity", "name": "Electricity", "group": "Bills & Utilities", "total": "1828.00", "transactionCount": 1, "share": 0.0213 },
    { "categoryId": "103dd513-0f84-5c88-9bc1-5ad2c8af4bfd", "slug": "health", "name": "Health & Medical", "group": "Health", "total": "1255.00", "transactionCount": 3, "share": 0.0146 },
    { "categoryId": "8e372439-3b20-5563-a3ec-8aec7a8fb028", "slug": "mobile_internet", "name": "Mobile & Internet", "group": "Bills & Utilities", "total": "999.00", "transactionCount": 1, "share": 0.0117 },
    { "categoryId": "049970b5-de95-5840-8836-aaab2a181fb7", "slug": "subscriptions", "name": "Subscriptions", "group": "Lifestyle", "total": "649.00", "transactionCount": 1, "share": 0.0076 },
    { "categoryId": "89811df2-f266-5b13-8e94-9f26d6fca2de", "slug": "personal_care", "name": "Personal Care", "group": "Lifestyle", "total": "604.00", "transactionCount": 2, "share": 0.0071 },
    { "categoryId": "3855f891-475c-5e7c-bde5-c4f284f83de2", "slug": "transport_fuel", "name": "Transport & Fuel", "group": "Transport", "total": "591.00", "transactionCount": 3, "share": 0.0069 },
    { "categoryId": "5e0ea12e-ec2e-58cf-8eeb-d6b5892f310d", "slug": "dining_out", "name": "Dining Out", "group": "Food", "total": "106.00", "transactionCount": 2, "share": 0.0012 }
  ],
  "algorithmVersion": "1.1"
}
```
(`0.129` is `0.1290`; JSON drops trailing zeros on numbers.)

### `GET /api/v1/analytics/trends`
Query: `months` (1–24, default 6), `endMonth` (`YYYY-MM`, default current month; not in the
future). One row per calendar month, **oldest first**; months without transactions are
returned with `"0.00"` values and `savingsRate: null`. The current month is partial (to today).

`GET /api/v1/analytics/trends?months=6&endMonth=2026-11` (demo data):
```json
{
  "currency": "INR",
  "months": [
    { "month": "2026-06", "income": "120000.00", "expenses": "96964.32", "investments": "15000.00", "netSavings": "23035.68", "netCashFlow": "8035.68", "savingsRate": 0.192 },
    { "month": "2026-07", "income": "120000.00", "expenses": "89980.95", "investments": "15000.00", "netSavings": "30019.05", "netCashFlow": "15019.05", "savingsRate": 0.2502 },
    { "month": "2026-08", "income": "120000.00", "expenses": "90040.75", "investments": "15000.00", "netSavings": "29959.25", "netCashFlow": "14959.25", "savingsRate": 0.2497 },
    { "month": "2026-09", "income": "120000.00", "expenses": "96052.15", "investments": "15000.00", "netSavings": "23947.85", "netCashFlow": "8947.85", "savingsRate": 0.1996 },
    { "month": "2026-10", "income": "120000.00", "expenses": "101098.57", "investments": "15000.00", "netSavings": "18901.43", "netCashFlow": "3901.43", "savingsRate": 0.1575 },
    { "month": "2026-11", "income": "120000.00", "expenses": "85732.47", "investments": "15000.00", "netSavings": "34267.53", "netCashFlow": "19267.53", "savingsRate": 0.2856 }
  ],
  "algorithmVersion": "1.1"
}
```

---

## Dashboard

### `GET /api/v1/dashboard/overview`
Everything the dashboard shows, in one call (contract **v0.4**, `algorithmVersion: "dashboard-1.1"`).
Implemented.

**v0.4 changes (additive; awaiting Sahil's sign-off).** Same shape as v0.3; no field renamed,
removed or retyped. Changes:
1. `availability.reasons` added: `{healthScore, upcomingBills, leaks}`, each a reason code
   when its flag is `false`, `null` when `true`.
2. The flags now reflect real data (they were always `false` in v0.3): `healthScore` from
   `GET /health-score` (M5), `upcomingBills` from tracked recurring payments (M1), `leaks`
   from `GET /insights/leaks` (M3).
3. `leaks[].basis` added (`actual_cost_change`, `actual_cost` or `possible_duplicate_charge`).
4. `algorithmVersion` is `"dashboard-1.1"`.

All v0.3 figures (`thisMonth`, `netSurplusThisMonth`, `cashflow`, `spendingByCategory`) are
calculated exactly as before.

| | |
|---|---|
| Auth | **Required:** `Authorization: Bearer <accessToken>`. Only the logged-in user's data is used. |
| Query parameters | **None.** Any parameter returns `422 UNKNOWN_QUERY_PARAMETER` with `"allowed": []`. |
| "Today" and "this month" | India Standard Time. `thisMonth` covers the 1st of the current month up to and including `asOf` (month to date). |
| Success | `200 OK` |

#### How each transaction type counts this month

| Transaction type | `income` | `expenses` | `investments` | `netSurplusThisMonth` |
|---|---|---|---|---|
| `income` (salary, freelance, interest…) | counted | — | — | added |
| `expense` (rent, EMI, groceries, bills…) | — | counted | — | subtracted |
| `investment` (SIP, stocks, FD, PPF/EPF/NPS, gold) | — | **excluded** | counted | **not subtracted** |
| `transfer` (between own accounts, credit-card bill payments) | excluded | excluded | excluded | no effect |

**`netSurplusThisMonth` = `thisMonth.income − thisMonth.expenses`.** It's the surplus
**before investments**, not the cash actually left over. Investments (including SIPs) are
reported separately in `thisMonth.investments` and are **not** subtracted. `savingsRate` is
`netSurplusThisMonth ÷ income` on the same basis, so it's a surplus rate.

#### Response fields

| Field | Type | Meaning |
|---|---|---|
| `asOf` | date | Today in IST, the date the figures are calculated for |
| `currency` | `"INR"` | Always `"INR"` |
| `availability.healthScore` | boolean | `true` when the health score could be calculated (at least 3 of its 6 factors measurable) |
| `availability.upcomingBills` | boolean | `true` when the user has at least one **active tracked** recurring payment (manual or confirmed) |
| `availability.leaks` | boolean | `true` when there are transactions in at least **2 full months** before the current one |
| `availability.reasons` | object | v0.4. `healthScore`: `"insufficient_data"` \| `null`; `upcomingBills`: `"no_tracked_recurring_payments"` \| `null`; `leaks`: `"insufficient_history"` \| `null` (`null` when the flag is `true`) |
| `healthScore` | object \| `null` | `{score: 0–100, band: "critical"\|"fragile"\|"steady"\|"strong", changeFromLastMonth: integer\|null, factors: [{id, label, score, note}]}` from `GET /health-score`, listing only the **measured** factors; `null` exactly when `availability.healthScore` is `false` |
| `thisMonth.month` | `"YYYY-MM"` | Current month |
| `thisMonth.income` | money (≥ 0) | Income transactions, month to date |
| `thisMonth.expenses` | money (≥ 0) | **Non-investment** expenses, month to date. Excludes investments and transfers. |
| `thisMonth.investments` | money (≥ 0) | Investment outflows month to date, **including SIPs**. Not part of `expenses`. |
| `thisMonth.savingsRate` | ratio \| `null` | `netSurplusThisMonth ÷ income`. `null` when income is 0; negative when overspending; never above 1. |
| `netSurplusThisMonth` | money (may be negative) | `income − expenses`. Surplus before investments, **not** cash remaining. |
| `cashflow[]` | array of 6 | Oldest first, ending with the current (partial) month. Each: `{month, income, expenses}`; `expenses` excludes investments. Months with no activity show `"0.00"`. |
| `spendingByCategory[]` | array | This month's non-investment expense categories with spending, largest first. Each: `{categoryId, category, amount, share, changeVsLastMonth}`. |
| `spendingByCategory[].categoryId` | UUID \| `null` | `null` for "Uncategorised". Use as the React key. |
| `spendingByCategory[].share` | ratio 0–1 | Rounded to 4 decimals; shares sum to **approximately 1** (small rounding differences are possible). |
| `spendingByCategory[].changeVsLastMonth` | ratio \| `null` | This month so far vs. the same days last month (end day capped at that month's length). `null` when last month had no spending in that category. Can exceed 1 or be negative. |
| `upcomingBills[]` | array | Unpaid **expense and investment** payments from `GET /recurring/upcoming?days=30`: the current cycle's overdue ones and those due in the next 30 days (paid ones and income are left out), oldest first. `[]` while `availability.upcomingBills` is `false` |
| `upcomingBillsTotal` | money \| `null` | Sum of `upcomingBills[].amount`; `null` exactly when `availability.upcomingBills` is `false` |
| `leaks[]` | array | This month's leaks from `GET /insights/leaks`; `[]` while `availability.leaks` is `false` |
| `leaksMonthlyTotal` | money \| `null` | **Actual** costs only (`actual_cost` and `actual_cost_change`); possible duplicates are never included. `null` exactly when `availability.leaks` is `false` |
| `algorithmVersion` | string | `"dashboard-1.1"` |

Money values are 2-decimal strings; ratios are JSON numbers rounded half-up to 4 decimals
(`0.454` is the same as `0.4540`).

**Upcoming bill shape:**
`{id: "<recurringPaymentId>:<dueDate>", recurringPaymentId, name, kind: "rent"|"emi"|"sip"|"bill"|"subscription"|"insurance"|"other", dueDate, amount, amountIsEstimate, status: "overdue"|"due_soon"|"scheduled"}`.
Status rules (from M1): `overdue` = due date passed and not paid; `due_soon` =
due between today and today + 7 (inclusive); `scheduled` = due between today + 8 and
today + 30.

**Money leak shape:** `{id, title, description, kind: "subscription"|"fees"|"interest"|"duplicate"|"other", estimatedMonthlyLoss, basis}`. For `basis: "possible_duplicate_charge"`, `estimatedMonthlyLoss` is the possible extra charge, not a confirmed loss.

#### Empty states

| Situation | Response | Suggested display |
|---|---|---|
| No tracked recurring payments | `upcomingBills: []`, `upcomingBillsTotal: null`, `availability.upcomingBills: false`, reason `no_tracked_recurring_payments` | "Confirm your recurring payments" (link to the recurring page), **not** "no payments due" |
| Tracked, nothing due | `upcomingBills: []`, `upcomingBillsTotal: "0.00"`, `availability.upcomingBills: true` | "No payments due in the next 30 days" |
| Too little history | `leaks: []`, `leaksMonthlyTotal: null`, `availability.leaks: false`, reason `insufficient_history` | "Not enough history yet" |
| No leaks found | `leaks: []`, `leaksMonthlyTotal: "0.00"`, `availability.leaks: true` | "No leaks found" |
| Health score not measurable | `healthScore: null`, `availability.healthScore: false`, reason `insufficient_data` | "Add more data" (details: `GET /health-score`) |
| Brand-new user | All money `"0.00"`, `savingsRate: null`, 6 zero months, empty lists | Normal empty states |

#### Example

Fictional figures, `asOf` 20 Nov 2026. Expenses ₹65,517.40 exclude the ₹15,000.00 SIP;
net surplus ₹1,20,000 − ₹65,517.40 = ₹54,482.60 (investments not subtracted); savings rate
0.454. A backend test (`tests/test_dashboard_engine.py`, `EXPECTED_EXAMPLE`) reproduces this
response exactly.

<!-- dashboard-overview-example: must equal EXPECTED_EXAMPLE in backend/tests/test_dashboard_engine.py -->
```json
{
  "asOf": "2026-11-20",
  "currency": "INR",
  "availability": { "healthScore": false, "upcomingBills": false, "leaks": false,
                    "reasons": { "healthScore": "insufficient_data",
                                 "upcomingBills": "no_tracked_recurring_payments",
                                 "leaks": "insufficient_history" } },
  "healthScore": null,
  "thisMonth": {
    "month": "2026-11",
    "income": "120000.00",
    "expenses": "65517.40",
    "investments": "15000.00",
    "savingsRate": 0.454
  },
  "netSurplusThisMonth": "54482.60",
  "cashflow": [
    { "month": "2026-06", "income": "120000.00", "expenses": "96964.32" },
    { "month": "2026-07", "income": "120000.00", "expenses": "89980.95" },
    { "month": "2026-08", "income": "120000.00", "expenses": "90040.75" },
    { "month": "2026-09", "income": "120000.00", "expenses": "96052.15" },
    { "month": "2026-10", "income": "120000.00", "expenses": "101098.57" },
    { "month": "2026-11", "income": "120000.00", "expenses": "65517.40" }
  ],
  "spendingByCategory": [
    { "categoryId": "498d397d-1efb-5ecd-bd88-4edb899dbc19", "category": "Loan EMI", "amount": "32500.00", "share": 0.496, "changeVsLastMonth": 0 },
    { "categoryId": "5b89fc46-14ab-5d1c-970c-cd038454597b", "category": "Rent", "amount": "28000.00", "share": 0.4274, "changeVsLastMonth": 0 },
    { "categoryId": "fb4946a6-9612-5b42-8af1-d5b1fa0562ae", "category": "Groceries", "amount": "2146.40", "share": 0.0328, "changeVsLastMonth": -0.1094 },
    { "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086", "category": "Food Delivery", "amount": "1572.00", "share": 0.024, "changeVsLastMonth": 0.3322 },
    { "categoryId": "c45dc568-65c6-57de-aa11-1a99fdcde58f", "category": "Shopping", "amount": "1299.00", "share": 0.0198, "changeVsLastMonth": null }
  ],
  "upcomingBills": [],
  "upcomingBillsTotal": null,
  "leaks": [],
  "leaksMonthlyTotal": null,
  "algorithmVersion": "dashboard-1.1"
}
```

#### Errors

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | No token, or an invalid or expired one (also sends `WWW-Authenticate: Bearer`). Clear the cookie and go to `/login`. |
| 422 | `UNKNOWN_QUERY_PARAMETER` | Any query parameter is sent |
| 503 | `DATABASE_NOT_CONFIGURED` | No database configured |
| 500 | `INTERNAL_ERROR` | Unexpected failure |

```json
{ "error": { "code": "NOT_AUTHENTICATED", "message": "Invalid or expired token", "details": null } }
```
```json
{ "error": { "code": "UNKNOWN_QUERY_PARAMETER", "message": "Unknown query parameter(s): month", "details": { "unknown": ["month"], "allowed": [] } } }
```

Display labels for these fields are in [`FRONTEND_INTEGRATION.md`](FRONTEND_INTEGRATION.md).

---

## Recurring payments (Phase 2 M1)

Payments that repeat: salary, rent, EMIs, SIPs, bills and subscriptions. All endpoints require
`Authorization: Bearer <accessToken>` and only see the caller's data; another user's payment
returns `404 RECURRING_NOT_FOUND`. Nothing is tracked automatically: detected patterns are
**candidates** until the user confirms them.

### Recurring payment object

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `name` | string | 1–80 characters |
| `kind` | enum | `salary`, `rent`, `emi`, `sip`, `bill`, `subscription`, `insurance`, `other` |
| `txnType` | enum | `expense`, `income` or `investment` (never `transfer`) |
| `amount` | money string | Positive; the expected amount per payment |
| `frequency` | enum | `weekly`, `monthly`, `quarterly`, `yearly` |
| `dayOfMonth` | integer or `null` | 1–31 (clamped to short months: 31 → 30 Apr, 28/29 Feb). `null` for weekly payments, which repeat every 7 days from `startDate` |
| `startDate` | date | Schedule start date (from `2000-01-01`; may be in the future). No due date falls before it. Monthly, quarterly and yearly due dates fall on `dayOfMonth` on or after it; weekly ones every 7 days from it. A confirmed weekly candidate starts at its latest payment on the usual weekday |
| `endDate` | date or `null` | Last possible due date |
| `merchant` | string or `null` | Up to 120 characters. Used to match transactions (see bills) |
| `categoryId`, `accountId` | UUID or `null` | Must be visible to / owned by the user; the category's kind must equal `txnType` |
| `isActive` | boolean | Inactive payments produce no due dates |
| `source` | `manual` or `detected` | Read-only |
| `nextDueDate` | date or `null` | Read-only, computed from today (IST); `null` when inactive or ended |

### `GET /api/v1/recurring`
Tracked payments ordered by name, plus **amount-change alerts**: when the most recent payment
for an active item differs from its tracked `amount` by **at least 5% and at least ₹10**.

Payments that count for an alert (last 120 days):
- transactions **linked** to the item, and
- an unlinked transaction only when it is the **only plausible payment in a due-date window**:
  same type, merchant and account (when both known), dated within 5 days (2 for weekly) of a
  due date. Windows with two or more such transactions are skipped. If another tracked item
  shares the merchant, the amount must also be within 15% of this one.

So a food order at the merchant of a subscription (Swiggy One and a Swiggy order) is never
reported as a price rise. Utility bills (`kind: bill`) can still produce `info` alerts because
their amounts vary.

```json
{
  "items": [ { "id": "…", "name": "Netflix", "kind": "subscription", "txnType": "expense", "amount": "649.00",
               "frequency": "monthly", "dayOfMonth": 20, "startDate": "2026-06-20", "endDate": null,
               "merchant": "Netflix", "categoryId": null, "accountId": null, "isActive": true,
               "source": "manual", "nextDueDate": "2026-12-20" } ],
  "alerts": [
    {
      "severity": "warning",
      "code": "RECURRING_AMOUNT_CHANGED",
      "message": "Netflix: the last payment on 20 Nov 2026 was ₹799.00, ₹150.00 more than the ₹649.00 you track.",
      "details": { "recurringPaymentId": "…", "transactionId": "…", "trackedAmount": "649.00",
                   "latestAmount": "799.00", "change": "150.00", "changeRatio": 0.2311 }
    }
  ]
}
```
An alert's `severity` is `warning` for an increase and `info` for a decrease. The alert
`{severity, code, message, details}` shape is shared by later modules; branch on `code`.

### `POST /api/v1/recurring`
Track a payment manually (any frequency; quarterly and yearly are manual-only). Body: the
object's writable fields; `name`, `kind`, `txnType`, `amount`, `frequency` and `startDate` are
required. `dayOfMonth` defaults to `startDate`'s day (not allowed for weekly). `isActive`
defaults to `true`.

```json
{ "name": "Netflix", "kind": "subscription", "txnType": "expense", "amount": "649.00",
  "frequency": "monthly", "dayOfMonth": 20, "startDate": "2026-06-20", "merchant": "Netflix" }
```
`201 Created`: the object.

**Duplicates.** A new payment is a duplicate (`409 RECURRING_ALREADY_TRACKED`) only when an
existing tracked payment (active or not) has **all** of: the same type and normalised merchant,
an amount within 15%, the same schedule (same frequency and a day of month within 3 days, or
the same weekday; quarterly/yearly also the same month), and the same account (or either has
none). Everything else is a separate payment and is allowed, for example two ₹5,000 SIPs on the
5th and the 10th, two plans at one merchant, or the same amount from two different accounts.
A payment without a merchant is never treated as a duplicate.

### `PATCH /api/v1/recurring/{id}`
Partial update; only sent fields change. `name`, `kind`, `txnType`, `amount`, `frequency`,
`startDate` and `isActive` can't be `null`. Schedule rules are checked on the result; switching
to `weekly` clears `dayOfMonth`. The duplicate rule is re-checked when the type, merchant,
amount, schedule or account changes, and when an inactive payment is re-activated
(`isActive: true`). `200 OK`: the object.

### `DELETE /api/v1/recurring/{id}`
`204 No Content`. Transactions linked to the payment are kept (and unlinked).

### `GET /api/v1/recurring/candidates`
Patterns detected in the last 365 days that are **not tracked yet**, calculated on request
(nothing is saved). Highest confidence first.

Detection rules (monthly and weekly only):
- Income, expense and investment transactions **with a merchant**, grouped by type +
  normalised merchant (lower-case, punctuation and 4+ digit runs removed). Transfers are ignored.
- A merchant paid more than 1.25 times per active month is split into separate series by
  **schedule first** (day of month; weekly patterns by amount group) and **amount second**.
  Such a split series must look like a fixed charge: all amounts within ±15%, or the exact same
  amount in ≥ 75% of consecutive payments (a price step 649 → 799 still qualifies; random
  food orders do not).
- **Keys:** a merchant with one candidate uses `"<type>:<merchant>"`. With several, the key
  gets the schedule slot, which does not change when the price does
  (`"expense:netflix:d05"`, `"expense:netflix:d20"`, weekly `"…:mon"`), plus the amount only
  if two share a slot (`"expense:netflix:d20:199.00"`).
- Weekly patterns in discretionary categories (food delivery, dining out, shopping,
  entertainment, travel, personal care, groceries, gifts) are shown only when the amount is
  fixed (all within ±2%): a regular Friday takeaway is a habit, not a bill.
- **Monthly:** ≥ 3 payments, ≥ 75% of gaps 27–33 days, last one ≤ 50 days ago.
  **Weekly:** ≥ 4 payments, ≥ 75% of gaps 6–8 days, last one ≤ 14 days ago.
- `confidence` = 0.4 × regularity + 0.3 × amount stability (share within ±15% of the median)
  + 0.3 × min(payments ÷ 6, 1) (÷ 8 for weekly). Only candidates with ≥ 0.60 are returned.
- `amountChange`: latest payment vs the median of the previous (up to) 3;
  `isSignificant` when ≥ 5% **and** ≥ ₹10.
- `isSubscription`: category `subscriptions`/`entertainment`, a fixed amount, ≤ ₹2,000.

```json
{
  "asOf": "2026-12-02",
  "algorithmVersion": "recurring-1.1",
  "items": [
    {
      "matchKey": "expense:netflix", "name": "Netflix", "merchant": "Netflix", "txnType": "expense",
      "suggestedKind": "subscription", "frequency": "monthly", "dayOfMonth": 20, "weekday": null,
      "typicalAmount": "649.00", "latestAmount": "799.00",
      "amountChange": { "previousAmount": "649.00", "latestAmount": "799.00", "change": "150.00",
                        "changeRatio": 0.2311, "isSignificant": true },
      "occurrences": 6, "firstSeen": "2026-06-20", "lastSeen": "2026-11-20", "nextDueDate": "2026-12-20",
      "confidence": 0.95, "isSubscription": true, "categoryId": "049970b5-de95-5840-8836-aaab2a181fb7",
      "accountId": null
    }
  ]
}
```
`weekday` (`"monday"` … `"sunday"`, the most common one) is set for weekly candidates,
`dayOfMonth` for monthly ones (the median day, treating 30/31 and 1 as neighbours).

### `POST /api/v1/recurring/candidates/confirm`
```json
{ "matchKey": "expense:netflix", "name": "Netflix Premium", "kind": "subscription" }
```
`name` and `kind` are optional (defaults: the merchant and `suggestedKind`). The server
recomputes the candidates and tracks the one with this key: `source: "detected"`, `amount` =
the latest payment; monthly payments start at `firstSeen`, weekly ones at the latest payment
on the usual weekday. The stored key is the candidate's key when free, otherwise a free variant
(see Duplicates). `201 Created`: the object. The candidate no longer appears in the list.
Errors: `404 CANDIDATE_NOT_FOUND`, `409 RECURRING_ALREADY_TRACKED` (also when two confirmations
of the same candidate arrive at the same time).

*Rejecting a candidate needs a small new table (designed, awaiting approval) and is not
available yet.*

### `GET /api/v1/recurring/upcoming?days=30`
For each active payment: the **current billing cycle's due date** (its latest due date on or
before today, so an unpaid bill stays `overdue` until the next due date, however long ago it
was) plus every due date up to `days` ahead (`days` 7–60, default 30). Oldest first.

| `status` | Meaning |
|---|---|
| `paid` | A matching payment was found (see below); `paidTransactionId` is set |
| `overdue` | Due date has passed, no matching payment |
| `due_soon` | Due today or within 7 days |
| `scheduled` | Due in 8 or more days |

**When is a bill paid?** Only when there is strong evidence, never from the merchant alone:
1. a transaction **linked** to that recurring payment, dated from 5 days before the due date
   (2 for weekly) up to the day before the next due date (late payments count), or
2. an **unlinked** transaction with the same type, the same normalised merchant, the same
   account (when both have one) **and** an amount within 15% of the tracked amount, dated
   within 5 days (2 for weekly) of the due date.

Never after today. Each transaction pays at most one due date (linked first, then the closest
date). A payment without a merchant can only be paid through linked transactions. An unlinked
payment more than 5 days late is not assumed to be this bill: link it to mark the bill paid.

```json
{
  "asOf": "2026-12-02",
  "days": 30,
  "items": [
    { "id": "<rentId>:2026-12-01", "recurringPaymentId": "<rentId>", "name": "House rent", "kind": "rent",
      "txnType": "expense", "dueDate": "2026-12-01", "amount": "28000.00", "amountIsEstimate": false,
      "status": "paid", "paidTransactionId": "…" },
    { "id": "<netflixId>:2026-12-20", "recurringPaymentId": "<netflixId>", "name": "Netflix", "kind": "subscription",
      "txnType": "expense", "dueDate": "2026-12-20", "amount": "649.00", "amountIsEstimate": false,
      "status": "scheduled", "paidTransactionId": null }
  ],
  "totalDue": "649.00"
}
```
`amountIsEstimate` is `true` for `bill` payments (utility amounts vary). `totalDue` sums the
**unpaid** expense and investment items in the list.

### Recurring errors

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | Missing, invalid or expired token |
| 404 | `RECURRING_NOT_FOUND` | `PATCH`/`DELETE` of an unknown or another user's payment |
| 404 | `CANDIDATE_NOT_FOUND` | `confirm` with a key that is not a current candidate |
| 404 | `CATEGORY_NOT_FOUND` / `ACCOUNT_NOT_FOUND` | `categoryId` / `accountId` not visible to the user |
| 409 | `RECURRING_ALREADY_TRACKED` | Duplicate (see above), including two simultaneous requests |
| 409 | `DATA_CONFLICT` | The data changed while saving; reload and retry |
| 422 | `VALIDATION_ERROR` | Field rules (e.g. `txnType: "transfer"`, `dayOfMonth: 32`, float amounts, unknown keys) |
| 422 | `INVALID_SCHEDULE` | `endDate` < `startDate`, or `dayOfMonth` for weekly |
| 422 | `CATEGORY_TYPE_MISMATCH` | Category kind differs from `txnType` |
| 422 | `UNKNOWN_QUERY_PARAMETER` | A query parameter other than `days` on `/upcoming` |

### Known limitations (M1)
- Only transactions **with a merchant** are detected or matched; transfers (including
  credit-card bill payments) are never detected.
- Merchant names are compared after normalisation that keeps only Latin letters, digits and
  `&`: names in other scripts are not detected, and spellings that normalise differently
  ("NETFLIX.COM" vs "Netflix") don't match without a link.
- Two identical plans at one merchant on the same day and amount are ambiguous and are not
  detected; add them manually.
- A detected or manual payment whose actual day differs from its tracked day by more than 3
  days is treated as a different payment.
- Variable bills more than 15% away from the tracked amount show as unpaid unless linked.
- Income items (salary) appear in upcoming bills; `paid` there means received.
- Inactive payments still count for the duplicate rule (re-activate instead of re-adding).
- A candidate can't be rejected yet (needs the proposed `dismissals` table).
- The stored `recurring_payments.next_due_date` column is not maintained; `nextDueDate` in
  responses is always computed.
- Detection uses the last 365 days and today's date in India time.

---

## Budgets (Phase 2 M2)

Monthly spending limits per **expense** category. The month's overall budget is the sum of its
category budgets. All endpoints require `Authorization: Bearer <accessToken>` and only see the
caller's budgets; another user's budget returns `404 BUDGET_NOT_FOUND`.

**How spending is counted.** `spent` = the sum of **expense** transactions in that category and
month (up to today for the current month). Income, investments and transfers never count, so a
refund recorded as income does not reduce `spent` (the same rule as analytics and the
dashboard). Each transaction belongs to one category, so nothing is counted twice.

**Status** (checked in this order):

| `status` | When |
|---|---|
| `exceeded` | `spent` > `limitAmount` |
| `warning` | `utilization` ≥ 0.80, **or** (current month, from the 5th) `projectedSpend` > `limitAmount` |
| `healthy` | otherwise |

`projectedSpend` = `spent` ÷ share of the month elapsed (current month, from the 5th);
`null` before the 5th and for future months; equal to `spent` for past months.
`utilization` = `spent` ÷ `limitAmount` (a ratio; above 1 when exceeded).

### Budget object

| Field | Type | Notes |
|---|---|---|
| `id` | UUID | |
| `categoryId`, `category`, `categoryGroup`, `isEssential` | | The expense category |
| `month` | `"YYYY-MM"` | |
| `limitAmount` | money | Positive |
| `spent` | money | See above |
| `remaining` | money | max(0, limit − spent) |
| `overBy` | money | max(0, spent − limit) |
| `utilization` | ratio | 4 decimals |
| `projectedSpend` | money or `null` | See above |
| `status` | `healthy` / `warning` / `exceeded` | |
| `transactionCount` | integer | Expense transactions counted |

### `GET /api/v1/budgets?month=YYYY-MM`
`month` defaults to the current month (IST); allowed from `2000-01` to 12 months ahead.
Budgets are ordered by category name.

```json
{
  "month": "2026-12",
  "asOf": "2026-12-10",
  "monthPhase": "current",
  "algorithmVersion": "budgets-1.0",
  "items": [
    { "id": "…", "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086", "category": "Food Delivery",
      "categoryGroup": "Food", "isEssential": false, "month": "2026-12", "limitAmount": "5000.00",
      "spent": "5420.00", "remaining": "0.00", "overBy": "420.00", "utilization": 1.084,
      "projectedSpend": "16802.00", "status": "exceeded", "transactionCount": 1 },
    { "id": "…", "categoryId": "fb4946a6-9612-5b42-8af1-d5b1fa0562ae", "category": "Groceries",
      "categoryGroup": "Food", "isEssential": true, "month": "2026-12", "limitAmount": "12000.00",
      "spent": "4100.00", "remaining": "7900.00", "overBy": "0.00", "utilization": 0.3417,
      "projectedSpend": "12710.00", "status": "warning", "transactionCount": 1 }
  ],
  "summary": {
    "budgetCount": 2, "totalLimit": "17000.00", "totalSpent": "9520.00", "totalRemaining": "7480.00",
    "totalOverBy": "0.00", "utilization": 0.56, "status": "exceeded",
    "counts": { "healthy": 0, "warning": 1, "exceeded": 1 }
  },
  "alerts": [
    { "severity": "critical", "code": "BUDGET_EXCEEDED",
      "message": "Food Delivery: ₹5,420.00 spent in Dec 2026, ₹420.00 over the ₹5,000.00 budget.",
      "details": { "budgetId": "…", "categoryId": "…", "month": "2026-12", "limitAmount": "5000.00",
                   "spent": "5420.00", "utilization": 1.084, "projectedSpend": "16802.00" } },
    { "severity": "warning", "code": "BUDGET_PROJECTED_OVERSPEND",
      "message": "Groceries: at this pace about ₹12,710.00 by the end of Dec 2026, over the ₹12,000.00 budget.",
      "details": { "…": "…" } }
  ]
}
```
`summary.totalSpent` covers budgeted categories only. `summary.status` is the worst status
(`null` with no budgets). One alert per budget, the most serious that applies:
`BUDGET_EXCEEDED` (critical), `BUDGET_NEAR_LIMIT` (warning, ≥ 80% used), or
`BUDGET_PROJECTED_OVERSPEND` (warning).

### `POST /api/v1/budgets`
```json
{ "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086", "month": "2026-12", "limitAmount": "5000.00" }
```
`201 Created`: the budget object (with this month's usage). One budget per category per month:
a second one is `409 BUDGET_ALREADY_EXISTS` (`details.budgetId`); update it instead.

### `PATCH /api/v1/budgets/{id}`
`{"limitAmount": "6000.00"}` (required). Category and month can't change: delete and create a
new budget to move one. `200 OK`: the budget object.

### `DELETE /api/v1/budgets/{id}`
`204 No Content`.

### `GET /api/v1/budgets/recommendations?month=YYYY-MM`
Suggested limits from the **median of the previous 3 full months'** spending: × 1.05 for
essential categories, × 0.90 for discretionary ones, rounded **up** to the next ₹100. Only
months in which you recorded any transaction count; fewer than 2 such months gives
`basis: "insufficient_history"` and `recommendedLimit: null`. Covers categories you spent in,
plus categories that already have a budget this month.

```json
{
  "month": "2026-12",
  "basedOnMonths": ["2026-09", "2026-10", "2026-11"],
  "items": [
    { "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086", "category": "Food Delivery",
      "isEssential": false, "monthsOfHistory": 3, "medianMonthlySpend": "4800.00",
      "recommendedLimit": "4400.00", "basis": "discretionary_minus_10_percent", "currentLimit": null }
  ]
}
```
Ordered by median spend, largest first.

### Budget errors

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | Missing, invalid or expired token |
| 404 | `BUDGET_NOT_FOUND` | Unknown or another user's budget |
| 404 | `CATEGORY_NOT_FOUND` | `categoryId` not visible to the user |
| 409 | `BUDGET_ALREADY_EXISTS` | That category already has a budget that month (also on a simultaneous request) |
| 409 | `DATA_CONFLICT` | The data changed while saving; reload and retry |
| 422 | `CATEGORY_NOT_EXPENSE` | Budgets are for expense categories only |
| 422 | `INVALID_MONTH` | `month` not `YYYY-MM`, before 2000-01 or more than 12 months ahead |
| 422 | `VALIDATION_ERROR` | e.g. `limitAmount` zero, negative, a float or 3 decimals; unknown keys |
| 422 | `UNKNOWN_QUERY_PARAMETER` | Any query parameter other than `month` |

---

## Spending insights (Phase 2 M3)

Deterministic analysis of the caller's own transactions; every flag comes with a plain-language
explanation. All four endpoints take an optional `month=YYYY-MM` (default: the current month,
IST; not in the future) and require `Authorization: Bearer <accessToken>`.

**Comparison periods.** A past month is compared with the whole previous month. The current
month is compared **month-to-date** with the same days of the previous month (1–2 Dec vs
1–2 Nov), so a half-finished month is never compared with a full one (`isPartialMonth: true`).

### `GET /api/v1/insights/spending`
Spending by category vs the previous period, the biggest movers, unusual expenses and a summary
of tracked recurring payments.

```json
{
  "month": "2026-11", "asOf": "2026-12-02", "algorithmVersion": "insights-1.0", "isPartialMonth": false,
  "period": { "dateFrom": "2026-11-01", "dateTo": "2026-11-30" },
  "comparedTo": { "dateFrom": "2026-10-01", "dateTo": "2026-10-31" },
  "totalSpent": "85732.47", "previousTotalSpent": "101098.57", "change": "-15366.10", "changeRatio": -0.152,
  "categories": [
    { "categoryId": "…", "category": "Rent", "amount": "28000.00", "share": 0.3266, "transactionCount": 1,
      "previousAmount": "28000.00", "change": "0.00", "changeRatio": 0.0, "isNew": false }
  ],
  "biggestIncreases": [],
  "biggestDecreases": [
    { "categoryId": "…", "category": "Shopping", "amount": "…", "share": 0.0, "transactionCount": 0,
      "previousAmount": "…", "change": "-10843.00", "changeRatio": -0.7, "isNew": false }
  ],
  "unusualExpenses": [
    { "transactionId": "…", "date": "2026-11-15", "merchant": "Swiggy", "categoryId": "…",
      "category": "Food Delivery", "amount": "1800.00", "typicalAmount": "525.00", "timesTypical": 3.4,
      "historyCount": 6, "score": 11.47, "rule": "robust_z",
      "explanation": "₹1,800.00 at Swiggy on 15 Nov 2026 is 3.4x your typical Food Delivery spend of ₹525.00 (6 Food Delivery payments in the previous 180 days)." }
  ],
  "recurring": { "activeCount": 7, "monthlyOutflow": "79548.00", "subscriptionCount": 1, "subscriptionsMonthly": "649.00" }
}
```
Totals, the Rent row and `recurring` are the November 2026 demo-data figures; the demo data has no
unusual expenses, so that item is illustrative.

- `categories`: this period's expense categories (largest first, as in analytics), then
  categories that had spending only in the previous period (`amount` 0, `changeRatio` −1).
  `changeRatio` is `null` when the previous amount was 0 (`isNew: true`).
- `biggestIncreases` / `biggestDecreases`: up to 3 each, only changes of at least ₹500.
- **Unusual expense** (expenses in the period that are not linked to a recurring payment):
  compared with the same category over the previous 180 days (at least 5 payments).
  Flagged when the robust z-score 0.6745 × (amount − median) ÷ MAD ≥ 3.5 **and** the amount is
  at least ₹500 above the median **and** at least 2 × the median (`rule: "robust_z"`). When past spending is completely
  regular (MAD = 0), flagged at ≥ 3 × the median and ≥ ₹500 above it
  (`rule: "far_above_regular_spending"`, `score: null`). Uncategorised transactions are skipped.
- `recurring`: active tracked recurring payments as monthly equivalents (weekly × 52/12,
  quarterly ÷ 3, yearly ÷ 12); `monthlyOutflow` covers expense and investment payments.

### `GET /api/v1/insights/leaks`
Money leaks found in the period:

The stand-alone endpoint has **no global minimum history requirement**. It can find a fee
or a same-day possible duplicate in the requested month with no earlier months. A recurring
price increase needs comparable observations. Candidate detection looks back up to 365 days
and requires at least three monthly or four weekly occurrences, plus its regularity and
confidence checks. The dashboard applies a separate availability rule: at least two distinct
completed calendar months with activity within its six-month window, excluding the current
month. A successful stand-alone response with no findings has empty `items` and zero totals.

| `kind` | `basis` | Rule | Counts toward `actualMonthlyTotal` |
|---|---|---|---|
| `subscription` | `actual_cost_change` | A recurring payment's latest charge (in the period) rose by ≥ 5% **and** ≥ ₹10 (M1 rules, tracked or detected); `amount` = the increase per month | Yes |
| `fees` | `actual_cost` | Expenses in the `bank_charges` (Fees & Charges) category | Yes |
| `duplicate` | `possible_duplicate_charge` | See below; `amount` = the possible extra charge | **No** |

**Possible duplicate charge**: flagged only when **all** hold: both are expenses on the same
date, same account (or both none), same normalised merchant, exactly the same amount of at
least ₹200, same payment mode, neither is linked to a recurring payment, and if both have a
reference number they are identical. Not flagged if you paid that merchant that amount on 3 or
more separate days in the last 60 days (a habit, e.g. a commute fare). The wording always says
"possible"; it is never added to `actualMonthlyTotal`.

```json
{
  "month": "2026-11", "asOf": "2026-12-02", "algorithmVersion": "insights-1.0",
  "period": { "dateFrom": "2026-11-01", "dateTo": "2026-11-30" },
  "items": [
    { "id": "price_rise:<recurringPaymentId>:2026-11-20", "kind": "subscription", "basis": "actual_cost_change",
      "title": "Netflix price went up",
      "description": "₹649.00 → ₹799.00 since 20 Nov 2026: about ₹150.00 more a month.",
      "amount": "150.00", "countsTowardTotal": true, "transactionIds": ["…"] },
    { "id": "fees:2026-11", "kind": "fees", "basis": "actual_cost", "title": "Bank fees and charges",
      "description": "₹590.00 in 1 bank charge (Fees & Charges category) between 1 Nov 2026 and 30 Nov 2026.",
      "amount": "590.00", "countsTowardTotal": true, "transactionIds": ["…"] },
    { "id": "duplicate:<transactionId>", "kind": "duplicate", "basis": "possible_duplicate_charge",
      "title": "Possible duplicate charge",
      "description": "2 identical ₹1,249.00 payments to Amazon on 14 Nov 2026 (same account and payment mode). Check your bank statement; it may be a genuine repeat purchase.",
      "amount": "1249.00", "countsTowardTotal": false, "transactionIds": ["…", "…"] }
  ],
  "actualMonthlyTotal": "740.00",
  "possibleDuplicateTotal": "1249.00",
  "counts": { "subscription": 1, "fees": 1, "duplicate": 1 }
}
```
Order: price rises, fees, then possible duplicates (largest first within each).

### `GET /api/v1/insights/alerts`
All alerts for the month, most serious first (critical, warning, info), in the shared alert
shape:

| `code` | Severity | Source |
|---|---|---|
| `BUDGET_EXCEEDED` | critical | Budgets (M2) |
| `BUDGET_NEAR_LIMIT`, `BUDGET_PROJECTED_OVERSPEND` | warning | Budgets (M2) |
| `RECURRING_PRICE_RISE` | warning | Leaks |
| `POSSIBLE_DUPLICATE_CHARGE` | warning | Leaks |
| `BANK_FEES` | info | Leaks |
| `UNUSUAL_EXPENSE` | info | Unusual expenses |

```json
{ "month": "2026-11", "asOf": "2026-12-02",
  "items": [ { "severity": "critical", "code": "BUDGET_EXCEEDED", "message": "…", "details": { "…": "…" } } ],
  "counts": { "critical": 1, "warning": 2, "info": 2 } }
```
Leak alerts carry `details.leakId`, `amount`, `basis` and `transactionIds`; unusual-expense
alerts carry `transactionId`, `amount`, `typicalAmount` and `timesTypical`.

### `GET /api/v1/insights/summary`
One dashboard-ready snapshot of the month:

```json
{
  "month": "2026-11", "asOf": "2026-12-02", "isPartialMonth": false,
  "spending": { "totalSpent": "6287.00", "previousTotalSpent": "4400.00", "changeRatio": 0.4289, "topCategory": "Shopping" },
  "budgets": { "budgetCount": 1, "totalLimit": "2000.00", "totalSpent": "2498.00", "totalRemaining": "0.00",
               "totalOverBy": "498.00", "utilization": 1.249, "status": "exceeded",
               "counts": { "healthy": 0, "warning": 0, "exceeded": 1 } },
  "leaks": { "count": 3, "actualMonthlyTotal": "740.00", "possibleDuplicateTotal": "1249.00" },
  "unusualExpenseCount": 1,
  "alertCounts": { "critical": 1, "warning": 2, "info": 2 }
}
```

### Insight errors
`401 NOT_AUTHENTICATED`; `422 INVALID_MONTH` (not `YYYY-MM`, before 2000-01 or in the future);
`422 UNKNOWN_QUERY_PARAMETER` (anything other than `month`); shared database and unexpected errors.

### Known limitations (M2, M3)
- Budgets are per category; there is no separate "whole month" budget (the month's total is
  the sum of category budgets). A budget's category and month can't be changed.
- Spending counts expenses only; refunds recorded as income do not reduce a budget's `spent`.
- Recommendations apply −10% to discretionary categories even when the spending is a fixed
  subscription; they are suggestions only.
- Fees are found by category only (`bank_charges`); fees recorded in other categories are not.
- Duplicate detection is deliberately strict and misses duplicates on different dates,
  accounts or amounts. Leaks and unusual expenses can't be dismissed yet (needs the proposed
  `dismissals` table).
- Unusual-expense detection needs at least 5 payments in the category in the previous 180 days.

## Forecasting (Phase 2 M4)

Estimates for the coming months and a daily cash projection, from the caller's own
transactions, tracked recurring payments (M1) and account balances (M0). Both endpoints
require `Authorization: Bearer <accessToken>`. Every forecast figure is an **estimate**;
`disclaimer` says so. All arithmetic is `Decimal`.

**Method (per forecast month).**
- **Recurring flows:** each active tracked recurring payment adds its amount on every due date
  in the month (income, expense or investment).
- **Variable flows:** the median monthly total of **non-recurring** transactions over the
  months with activity among the 3 immediately preceding full calendar months. A transaction counts
  as recurring when it is linked to a tracked payment or matches one strictly (same type,
  merchant and account, amount within 15%), so nothing is counted twice. Transfers are
  excluded.
- `income` = recurring + variable income; `expenses` and `investments` likewise;
  `netSurplus` = income − expenses (before investments, as on the dashboard);
  `cashAfterInvestments` = netSurplus − investments.
- **Starting cash** (`balance`): each liquid account (savings, current, wallet, cash) with an
  entered balance catches up on the transactions recorded **on that account** after its own
  `balanceAsOf` (income adds; expenses, investments and transfers subtract). Credit cards and
  loans are excluded; accounts without a balance are listed, never guessed; transactions with
  no account since the oldest balance date are counted in `unassignedTransactionCount`;
  balances entered more than 30 days ago are `isStale`.
- `projectedClosingBalance`: the daily projection (below) at each month's end; `null` when no
  liquid account has a balance.

**Confidence** describes how much data the forecast had, not how accurate it is. Three checks
(each returned with a message): at least 3 history months; tracked recurring payments covered
at least 40% of last month's expenses; income is regular (tracked recurring income, or monthly
income varying by 10% or less). `high` = 3 met, `medium` = 2, `low` = 0–1.

**Accuracy** is measured separately by **backtesting**: each of the last (up to) 3 full months
is forecast using only earlier data, and compared with actual expenses. `expensesWape` =
Σ|forecast − actual| ÷ Σ actual. A month with ₹0 actual expenses has
`percentageError: null`; if all actuals are 0, `expensesWape` is `null` with
`reason: "no_actual_expenses"`; with fewer than 2 evaluable months (each needs 2 earlier months
with activity) `accuracy` is `null` and `accuracyUnavailableReason: "insufficient_history"`.
The backtest uses today's tracked recurring payments, so it may slightly overstate accuracy.

### `GET /api/v1/forecast`
`months` 1–3 (default 3): the calendar months **after** the current month.

```json
{
  "asOf": "2026-12-02", "algorithmVersion": "forecast-1.0", "horizonMonths": 3,
  "historyMonths": ["2026-09", "2026-10", "2026-11"],
  "forecasts": [
    { "month": "2027-01", "income": "120000.00", "expenses": "96028.15", "investments": "15000.00",
      "netSurplus": "23971.85", "cashAfterInvestments": "8971.85",
      "recurring": { "income": "120000.00", "expenses": "64548.00", "investments": "15000.00" },
      "variable": { "income": "0.00", "expenses": "31480.15", "investments": "0.00" },
      "projectedClosingBalance": null }
  ],
  "confidence": { "level": "high", "checks": [
    { "code": "history_months", "met": true, "message": "3 of the last 3 full months have transactions (needs 3)." },
    { "code": "recurring_coverage", "met": true, "message": "Recurring payments covered 74% of last month's expenses (needs 40%)." },
    { "code": "regular_income", "met": true, "message": "Income is tracked as a recurring payment." } ] },
  "accuracy": { "method": "backtest", "monthsEvaluated": 3, "expensesWape": 0.0961, "reason": null,
    "perMonth": [ { "month": "2026-09", "actual": "96052.15", "forecast": "90129.95", "absoluteError": "5922.20", "percentageError": 0.0617 } ] },
  "accuracyUnavailableReason": null,
  "balance": { "startingBalance": null, "accounts": [], "accountsWithoutBalance": ["Salary Account"],
               "unassignedTransactionCount": 0, "staleCount": 0 },
  "alerts": [],
  "disclaimer": "Estimates based on your recorded transactions and tracked recurring payments; not financial advice."
}
```
The illustrated response has no eligible balance snapshot. The `forecasts` and accuracy arrays above show one item each for brevity.
`alerts` holds low-balance warnings within the horizon.

### `GET /api/v1/forecast/cashflow`
Daily projected cash from **tomorrow** for `days` days (7–60, default 30): recurring payments
on their due dates plus the variable baseline spread evenly over each month (rounded to paise
per day). Needs at least one liquid account with a balance, otherwise
`422 BALANCE_REQUIRED` (`details.accountsWithoutBalance`).

Provide a dated opening snapshot as the account's `currentBalance` and `balanceAsOf` on
`POST /api/v1/accounts` or `PATCH /api/v1/accounts/{account_id}`. The projected starting cash
is the sum across active savings, current, wallet and cash accounts with snapshots after
rolling each snapshot forward on its own account. The ledger currently starts at the first
day of the month six months before `asOf`; use a recent snapshot if earlier movements would
otherwise be missing. Account-less transactions do not update any account's balance. A
monthly forecast can still return estimated flows without a snapshot, with
`balance.startingBalance` and `projectedClosingBalance` set to `null`.

```json
{
  "asOf": "2026-12-02", "algorithmVersion": "forecast-1.0", "days": 30,
  "startingBalance": "84250.00", "endingBalance": "94237.30",
  "lowBalanceThreshold": "23573.60", "thresholdSource": "default",
  "minimumBalance": "-24747.21", "minimumBalanceDate": "2026-12-31", "firstLowBalanceDate": "2026-12-05",
  "balance": { "startingBalance": "84250.00", "accounts": [
      { "accountId": "…", "name": "Salary Account", "enteredBalance": "84250.00", "balanceAsOf": "2026-11-30",
        "balanceToday": "84250.00", "isStale": false } ],
    "accountsWithoutBalance": [], "unassignedTransactionCount": 3, "staleCount": 0 },
  "daily": [ { "date": "2026-12-03", "inflow": "0.00", "outflow": "1015.49", "balance": "83234.51" } ],
  "alerts": [
    { "severity": "critical", "code": "NEGATIVE_BALANCE_PROJECTED", "message": "Your cash may run out: projected -₹24,747.21 on 31 Dec 2026.", "details": { "date": "2026-12-31", "projectedBalance": "-24747.21" } },
    { "severity": "warning", "code": "LOW_BALANCE_PROJECTED", "message": "…", "details": { "date": "2026-12-05", "projectedBalance": "20703.53", "threshold": "23573.60" } }
  ],
  "disclaimer": "…"
}
```
This illustrates an entered balance of ₹84,250 on 30 Nov. The `daily` array is shortened;
the endpoint returns all requested days.

**Low-balance threshold:** the profile's `lowBalanceThreshold` (`thresholdSource: "profile"`),
otherwise max(₹5,000, 25% of average monthly expenses over the history months)
(`"default"`). Alerts: `NEGATIVE_BALANCE_PROJECTED` (critical) when the projection goes below
₹0; `LOW_BALANCE_PROJECTED` (warning) on the first day below the threshold.

### Forecast errors
`401 NOT_AUTHENTICATED`; `422 VALIDATION_ERROR` (`months` outside 1–3, `days` outside 7–60);
`422 BALANCE_REQUIRED` (cash flow only); `422 UNKNOWN_QUERY_PARAMETER`; `503`.

---

## Financial health score (Phase 2 M5)

### `GET /api/v1/health-score`
A 0–100 score from six explained factors. Educational, not financial advice; it only uses
what you have recorded and never invents missing data.

| Factor (`id`) | Weight | Value | Score (0–100) |
|---|---|---|---|
| `savings_rate` | 25 | (income − expenses) ÷ income over the last 3 months with activity (investments count as savings) | value ÷ 30%, capped |
| `emergency_fund` | 20 | cash (M4 starting balance, or active emergency-fund goals if no balances) ÷ average monthly **essential** spending, in months | months ÷ target months (profile `emergencyFundTargetMonths`, default 6), capped |
| `emi_burden` | 20 | average monthly EMI (`loan_emi` category) ÷ average monthly income | 100 at ≤ 20%, 0 at ≥ 50%, linear between |
| `budget_adherence` | 15 | share of last month's budgets kept (spent ≤ limit) | value × 100 |
| `spending_stability` | 10 | coefficient of variation of monthly expenses over the last 3–6 months with activity | 100 at ≤ 10%, 0 at ≥ 40% |
| `investment_consistency` | 10 | months with any investment ÷ months with activity (3–6) | value × 100 |

**Combining:** score = Σ(weight × factor score) ÷ Σ(weights of the factors available),
rounded half-up. A factor that can't be measured is **missing** (with `missingReason` and a
recommendation saying what to add) and the remaining weights are re-balanced. With fewer than
3 factors, `score` and `band` are `null`. Bands: 80+ `strong`, 60–79 `steady`, 40–59
`fragile`, below 40 `critical`. `contribution` = the points a factor adds to the score.

**`changeFromLastMonth`:** today's score minus last month-end's score, both recalculated
**without** the emergency-fund factor (past balances aren't known), so like is compared with
like. `null` when either has fewer than 3 factors or there is no score.

**Recommendations:** each factor scoring below 70 (or missing) has one; `recommendations`
lists the three most important (lowest score first).

```json
{
  "asOf": "2026-12-02", "formulaVersion": "health-1.0", "score": 75, "band": "steady",
  "changeFromLastMonth": 1, "factorsAvailable": 5, "missingFactors": ["budget_adherence"],
  "explanation": "75/100 (steady) from 5 of 6 factors, weighted and re-balanced over the factors available. Strongest: Spending stability (100). Weakest: Emergency fund (52).",
  "recommendations": [
    "Set monthly budgets for your main spending categories.",
    "Build cash to cover 6 months of essential spending (about ₹4,63,281.24); you have about 3.1 months."
  ],
  "factors": [
    { "id": "savings_rate", "label": "Savings rate", "weight": 25, "available": true, "score": 71,
      "contribution": 20.9, "value": 0.2142, "valueUnit": "ratio", "target": "30% of income or more",
      "note": "You kept 21.4% of your income over the last 3 months after expenses (investments count as savings).",
      "recommendation": null, "missingReason": null },
    { "id": "budget_adherence", "label": "Budget discipline", "weight": 15, "available": false, "score": null,
      "contribution": null, "value": null, "valueUnit": "ratio", "target": "every budget kept",
      "note": "No budgets were set for Nov 2026.", "recommendation": "Set monthly budgets for your main spending categories.",
      "missingReason": "no_budgets" }
  ],
  "disclaimer": "An educational summary of your recorded finances, not financial advice. It only knows what you have entered."
}
```
(Abridged; figures from the demo data with its emergency-fund goal of ₹2,40,000.) The
`emi_burden` note always says that outstanding loan balances are not known, so total debt is
not judged.

Errors: `401 NOT_AUTHENTICATED`, `422 UNKNOWN_QUERY_PARAMETER` (it takes no parameters), `503`.

### Known limitations (M4, M5)
- Forecasts assume the recent pattern continues: one-off income or large purchases in the
  history months move the median only if they repeat.
- The projection may count a recurring payment due later this month that was already paid
  early; it doesn't know about transfers between your own accounts in the future.
- Cash forecasts need entered account balances; the demo accounts have none.
- The health score has no history endpoint yet; `changeFromLastMonth` excludes the
  emergency-fund factor.
- EMI burden uses EMI payments only (no loan balances).

---

## Demo data (development only)

### `POST /api/v1/dev/demo-data`
Loads **fictional** Indian demo data into **your own** (authenticated) account. Exists only when
the server runs with `ENVIRONMENT=development`; everywhere else it returns `404` and is hidden
from `/docs`.

The dataset (deterministic; same numbers every time for a given month):
- 6 full months before the current month, plus the current month up to today. That's 202 transactions as of 2 Dec 2026.
- A fictional Bengaluru professional:
  - ₹1,20,000 net salary
  - ₹28,000 rent and a ₹32,500 home-loan EMI
  - ₹15,000 monthly SIP
  - Seasonal electricity bills, broadband and an OTT subscription
  - Weekly grocery UPI payments, food-delivery orders, credit-card shopping and small everyday UPI payments
- A monthly credit-card bill payment recorded as a transfer.
- 2 accounts, 7 recurring payments, 2 goals and 3 budgets for the current month.

Request body (optional; `{}` or no body = first load):
```json
{ "reset": false, "confirm": null }
```
To **replace** demo data already loaded into your account:
```json
{ "reset": true, "confirm": "RESET DEMO DATA" }
```

`201 Created`:
```json
{
  "reset": false,
  "dateFrom": "2026-06-01",
  "dateTo": "2026-12-02",
  "accounts": 2,
  "transactions": 202,
  "recurringPayments": 7,
  "goals": 2,
  "budgets": 3,
  "profileCreated": true
}
```

Safety rules:
- Only the caller's account is ever read or written. The body can't name another user, because unknown keys are rejected.
- `409 USER_HAS_REAL_DATA`: the account has any non-demo data. Nothing is changed in this case. Use a fresh account for demos.
- `409 DEMO_DATA_EXISTS`: demo data is already loaded. Send the reset body to replace it.
- `422 CONFIRMATION_REQUIRED`: `reset: true` without the exact phrase `RESET DEMO DATA`.
- A reset deletes **only demo-marked rows** in your account, then reloads them.

Quick start for the frontend:
1. `POST /api/v1/auth/register` with a fresh email, e.g. `demo@paisapilot.local`.
2. `POST /api/v1/auth/login` to get `accessToken`.
3. `POST /api/v1/dev/demo-data` with `{}`.
4. Call any endpoint above.

The CLI equivalent, from `backend/`, is `python -m app.demo.seed --email demo@paisapilot.local`.

---

## CSV statement import

**Local verification.** Revisions `0001` through `0004` were applied in order to the
disposable PostgreSQL 17 database. Verification under READ COMMITTED covered concurrent
confirmations, concurrent preview requests, complete rollback, cross-user isolation,
expiry and cleanup, exact replay and duplicates, legitimate identical purchases, and
ambiguous duplicate review with an explicit transaction-type override. Confirmation,
retry, and history also agreed on UTC timestamps under an Asia/Calcutta session.


All three endpoints are implemented behind the existing FastAPI authentication. They require
database revision `0004` and the updated backend requirements. The Next.js server forwards the
bearer token from the session cookie. The backend obtains ownership solely from that token and
checks every destination account, preview and history row against that user. No endpoint accepts
`userId`, a mode, or a client-supplied transaction source.

### `POST /api/v1/statement-imports/preview`

Request: `multipart/form-data` with required parts `file` (a CSV file) and `accountId` (UUID of
an active real account owned by the caller). No query parameters. When sending `FormData`,
let the runtime set the multipart `Content-Type` and boundary. The file must end in `.csv`.
Limits are 1 MiB per file, 1 MiB plus 16 KiB for the complete multipart body, and
2,000 data records.

The supported format is comma-separated UTF-8, with an optional BOM. Required headers are
`date,description,debit,credit`; optional headers are `reference,currency`. Header names
are trimmed and case-insensitive. Dates are `YYYY-MM-DD` from 2000-01-01 through today in
IST. Exactly one amount must be positive, and the other can be empty or zero. Use plain
decimals with at most 12 integer and two fractional digits. Omitted currency defaults to
INR. A supplied currency must be INR. Quoted fields are supported.

~~~csv
date,description,debit,credit,reference,currency
2026-11-30,Swiggy order,735.78,,,INR
~~~

Debit defaults to `expense` and credit to `income`. Let users override the type at confirmation
for investments, own-account transfers, and other misclassifications. Display descriptions as
text. Row numbers are logical record positions with the header at 1.

`201 Created` creates a temporary, owner-bound preview valid for one hour. It saves
**no transactions** and leaves account balances unchanged. For example:

~~~json
{
  "importId": "9cb07964-f921-4c17-8967-c24b962007a2",
  "accountId": "97042c7d-b8e9-5e18-acf9-7050be5300a0",
  "status": "preview",
  "expiresAt": "2026-12-03T12:00:00Z",
  "counts": { "total": 1, "ready": 1, "duplicate": 0, "needsReview": 0, "invalid": 0 },
  "rows": [
    {
      "rowId": "r2", "rowNumber": 2, "status": "ready",
      "transaction": { "txnDate": "2026-11-30", "txnType": "expense",
                       "amount": "735.78", "description": "Swiggy order",
                       "paymentMode": "other", "reference": null },
      "issues": []
    }
  ]
}
~~~

Each row status is `ready`, `duplicate`, `needs_review` or `invalid`.
`transaction` is `null` for an invalid row. `issues` contains objects with `code` and
`message`. Valid rows that are financially ambiguous use `needs_review` and require an
explicit selection and transaction type at confirmation.

Errors use the shared envelope. Import errors are `401 NOT_AUTHENTICATED`,
`404 ACCOUNT_NOT_FOUND` for missing or foreign accounts, `409 IMPORT_ACCOUNT_INELIGIBLE`
for an owned inactive or demo account, `413 IMPORT_TOO_LARGE`, `415 UNSUPPORTED_STATEMENT_FORMAT`,
`422 VALIDATION_ERROR` for invalid input or `422 INVALID_STATEMENT` for an unreadable
statement, and `503` for database availability. Individual row problems appear in the
preview response.

### `POST /api/v1/statement-imports/{import_id}/confirm`

Request: UUID path parameter, no query parameters. JSON `rows` explicitly selects the
eligible preview rows to save. `txnType` is optional for ready rows and required for review
rows. A review row selection explicitly accepts its duplicate warning, if one exists.
Known duplicates and invalid rows are ineligible. All unselected rows are skipped.

~~~json
{ "rows": [{ "rowId": "r2", "txnType": "expense" }] }
~~~

`200 OK` returns an import record:

~~~json
{
  "importId": "9cb07964-f921-4c17-8967-c24b962007a2",
  "accountId": "97042c7d-b8e9-5e18-acf9-7050be5300a0",
  "status": "completed",
  "createdAt": "2026-12-03T10:00:00Z",
  "confirmedAt": "2026-12-03T10:07:00Z",
  "counts": { "total": 1, "imported": 1, "duplicates": 0, "invalid": 0, "skipped": 0 }
}
~~~

Recheck ownership, eligibility and duplicates at confirmation. Save selected rows with
`source: "import"` and the completed history record in one database transaction. A failure
rolls back the whole confirmation. Serialize competing confirmations for the same destination
account. Repeating the same confirmation returns the stored result without adding transactions.
A different selection or type override on a completed preview is a conflict. Send at least
one row and reuse the same selection and override values on retry. Row ordering is ignored.
The backend discards the original file bytes after parsing and clears the parsed payload on
confirmation or an expired preview attempt. A later successful preview also clears expired
payloads for that user. Unvisited expired previews require scheduled database cleanup before
production. History responses contain metadata and counts. Internally, confirmed batches
retain the file digest and accepted record positions for replay detection.

Errors: `401 NOT_AUTHENTICATED`; `404 IMPORT_NOT_FOUND` for unknown or foreign previews;
`410 IMPORT_PREVIEW_EXPIRED` while an owner-visible expiry record exists; `409 IMPORT_CONFLICT`
for a changed confirmation or stale duplicate findings; `409 IMPORT_ACCOUNT_INELIGIBLE` if
the destination can no longer be used; `422 VALIDATION_ERROR` for malformed or ineligible
selections; `503` for database availability.

### `GET /api/v1/statement-imports`

No body. Optional integer query parameters `page` (default 1, range 1–10,000) and
`pageSize` (default 20, range 1–100). `200 OK` returns completed imports for the
caller, newest confirmation first with an ID tie-breaker. The `items` use the same import
record shape as confirmation. An empty history is
`{"items":[],"page":1,"pageSize":20,"totalItems":0,"totalPages":0}`.
Errors: `401 NOT_AUTHENTICATED`, `422 VALIDATION_ERROR` or
`422 UNKNOWN_QUERY_PARAMETER`, and `503` for database availability.

### Duplicate detection and balance handling

- Exact replay uses the same previously confirmed file hash and row position for that user
  and account. The generic CSV format has no guaranteed bank transaction ID, so reference
  text is never a hard duplicate key.
  Keep replay identity per row so two identical purchases within one statement remain two
  rows and an exact retry does not add either one again. Deleting a transaction does not
  erase its confirmed import identity.
- Treat matching dates, amounts, and normalized descriptions as
  `needs_review`. This includes overlapping exports without stable bank identifiers.
  Retain legitimate repeats when the user selects them. Money Leaks' possible duplicate
  indicator is advisory and must never discard an import row.
- CSV debits and credits alone cannot establish an opening balance. Use the account
  balance fields after the user supplies and verifies a dated snapshot. Preview and confirm
  never infer, update, or overwrite a balance. Select a snapshot whose end-of-date balance
  is known so the existing forecast can apply later movements once.

## Stress Test

**Local verification.** On disposable PostgreSQL 17 at revision `0004`, the authenticated
user lookup and financial reads stayed on the same backend connection and transaction.
A concurrent committed balance update and linked imported transaction were invisible
to the in-flight simulation and visible to a fresh request. PostgreSQL rejected an
attempted update in the calculation transaction with SQLSTATE `25006`. Only synthetic
records created for this verification were cleaned up. Batch 4 requires no migration.


### Shared behavior

The new routes are read-only calculations under the authenticated user's real financial
dataset. They use one read-only PostgreSQL repeatable-read transaction for the active-user
lookup and all financial reads. Successful responses use `Cache-Control: no-store`. Send no
query parameters, owner ID, dataset selector, or account selector. Comparison evaluates
every scenario independently from the same immutable baseline and returns results in input order.

Stress Test projects 7–60 days, from tomorrow through the last projected day in IST.
Each scenario date or start date must be within that inclusive window. Supported objects:

| `kind` | Fields | Effect |
|---|---|---|
| `emergency_expense` | `date`, `amount` | One extra outflow on that date |
| `income_reduction` | `startDate`, integer `percent` (1–99) | Reduce scheduled and variable income from that date through the horizon. Round the remaining daily income to paise. |
| `income_loss` | `startDate` | Set all projected income to zero from that date through the horizon |
| `recurring_expense_increase` | `startDate`, `recurringPaymentId`, `increaseAmount` | Add the amount to each eligible occurrence of the caller's active tracked expense from that date through the horizon. Existing frequency, due dates and end date apply. A schedule with no occurrence in the projection has no effect. |

Dates are ISO calendar strings. Scenario amounts are positive plain INR decimal strings
(up to 12 integer and 2 fractional digits) or positive JSON integers. Result amounts are
two-decimal strings. The baseline uses the existing daily forecast and its low-balance
threshold. Alerts are recalculated for the changed series using that same threshold.
Deltas are scenario minus baseline. Each minimum refers to the minimum in its own series
and can occur on a different date.

**Balance interpretation.** `enteredBalance` and `balanceAsOf` are user-provided snapshots.
`balanceToday` and `startingBalance` are model estimates rolled forward from recorded
account activity. Future daily and closing cash figures are estimates. None is bank-verified.
Snapshots older than 30 days are marked stale. A snapshot before the loaded six-month
ledger window can miss intervening activity and adds a disclaimer. Active liquid accounts
without a snapshot appear in `accountsWithoutBalance` and do not contribute to starting
cash. Unassigned transactions do not move any account balance. With no eligible snapshot,
Stress Test returns `422 BALANCE_REQUIRED`. Demo-only users have no real-data baseline.

**Errors for both routes:** `401 NOT_AUTHENTICATED`, `404 RECURRING_NOT_FOUND` for missing,
foreign, inactive, ended or non-expense targets, `422 VALIDATION_ERROR` for invalid
request fields or out-of-window dates, `422 UNKNOWN_QUERY_PARAMETER`,
`422 SIMULATION_AMOUNT_OUT_OF_RANGE` when results exceed the supported money range,
`422 BALANCE_REQUIRED` with `details.accountsWithoutBalance`, and shared database errors.
Calculations are estimates and do not model taxes, borrowing, investment returns, or
changes in behavior. No financial records are modified.

Example error responses:

~~~json
{ "error": { "code": "BALANCE_REQUIRED", "message": "Add a current balance to at least one savings, current, wallet or cash account to project your cash flow", "details": { "accountsWithoutBalance": ["Example savings"] } } }
~~~

~~~json
{ "error": { "code": "RECURRING_NOT_FOUND", "message": "Recurring expense not found", "details": null } }
~~~

### `POST /api/v1/stress-test`

Bearer required. Send a single `scenario`.

Request

~~~json
{
  "days": 7,
  "scenario": {
    "kind": "emergency_expense",
    "amount": "1000.00",
    "date": "2026-12-06"
  }
}
~~~

`200 OK`

~~~json
{
  "scenario": {
    "kind": "emergency_expense",
    "amount": "1000.00",
    "date": "2026-12-06"
  },
  "projected": {
    "asOf": "2026-12-03",
    "algorithmVersion": "forecast-1.0",
    "days": 7,
    "startingBalance": "20000.00",
    "endingBalance": "19700.00",
    "lowBalanceThreshold": "5000.00",
    "thresholdSource": "default",
    "minimumBalance": "19300.00",
    "minimumBalanceDate": "2026-12-06",
    "firstLowBalanceDate": null,
    "balance": {
      "startingBalance": "20000.00",
      "accounts": [
        { "accountId": "00000000-0000-0000-0000-000000000011", "name": "Example savings", "enteredBalance": "20000.00", "balanceAsOf": "2026-12-03", "balanceToday": "20000.00", "isStale": false }
      ],
      "accountsWithoutBalance": [],
      "unassignedTransactionCount": 0,
      "staleCount": 0
    },
    "daily": [
      { "date": "2026-12-04", "inflow": "100.00", "outflow": "0.00", "balance": "20100.00" },
      { "date": "2026-12-05", "inflow": "100.00", "outflow": "0.00", "balance": "20200.00" },
      { "date": "2026-12-06", "inflow": "100.00", "outflow": "1000.00", "balance": "19300.00" },
      { "date": "2026-12-07", "inflow": "100.00", "outflow": "0.00", "balance": "19400.00" },
      { "date": "2026-12-08", "inflow": "100.00", "outflow": "0.00", "balance": "19500.00" },
      { "date": "2026-12-09", "inflow": "100.00", "outflow": "0.00", "balance": "19600.00" },
      { "date": "2026-12-10", "inflow": "100.00", "outflow": "0.00", "balance": "19700.00" }
    ],
    "alerts": [],
    "disclaimer": "Estimates based on your recorded transactions and tracked recurring payments; not financial advice."
  },
  "delta": {
    "endingBalance": "-1000.00",
    "minimumBalance": "-800.00"
  },
  "asOf": "2026-12-03",
  "algorithmVersion": "simulations-1.0",
  "baseline": {
    "asOf": "2026-12-03",
    "algorithmVersion": "forecast-1.0",
    "days": 7,
    "startingBalance": "20000.00",
    "endingBalance": "20700.00",
    "lowBalanceThreshold": "5000.00",
    "thresholdSource": "default",
    "minimumBalance": "20100.00",
    "minimumBalanceDate": "2026-12-04",
    "firstLowBalanceDate": null,
    "balance": {
      "startingBalance": "20000.00",
      "accounts": [
        { "accountId": "00000000-0000-0000-0000-000000000011", "name": "Example savings", "enteredBalance": "20000.00", "balanceAsOf": "2026-12-03", "balanceToday": "20000.00", "isStale": false }
      ],
      "accountsWithoutBalance": [],
      "unassignedTransactionCount": 0,
      "staleCount": 0
    },
    "daily": [
      { "date": "2026-12-04", "inflow": "100.00", "outflow": "0.00", "balance": "20100.00" },
      { "date": "2026-12-05", "inflow": "100.00", "outflow": "0.00", "balance": "20200.00" },
      { "date": "2026-12-06", "inflow": "100.00", "outflow": "0.00", "balance": "20300.00" },
      { "date": "2026-12-07", "inflow": "100.00", "outflow": "0.00", "balance": "20400.00" },
      { "date": "2026-12-08", "inflow": "100.00", "outflow": "0.00", "balance": "20500.00" },
      { "date": "2026-12-09", "inflow": "100.00", "outflow": "0.00", "balance": "20600.00" },
      { "date": "2026-12-10", "inflow": "100.00", "outflow": "0.00", "balance": "20700.00" }
    ],
    "alerts": [],
    "disclaimer": "Estimates based on your recorded transactions and tracked recurring payments; not financial advice."
  },
  "disclaimer": "Starting cash is estimated from user-entered snapshots and recorded account activity. Baseline and scenario cash are projections, not bank balances or financial advice. The model does not account for tax changes, borrowing, investment returns, or changes in spending behavior."
}
~~~

### `POST /api/v1/stress-test/compare`

Bearer required. Send 2–5 `scenarios`. The response contains the shared baseline once.
Each result includes its normalized scenario, its full projection, and its balance deltas.

Request

~~~json
{
  "days": 7,
  "scenarios": [
    { "kind": "emergency_expense", "amount": "1000.00", "date": "2026-12-06" },
    { "kind": "income_loss", "startDate": "2026-12-06" }
  ]
}
~~~

`200 OK`

~~~json
{
  "asOf": "2026-12-03",
  "algorithmVersion": "simulations-1.0",
  "baseline": {
    "asOf": "2026-12-03",
    "algorithmVersion": "forecast-1.0",
    "days": 7,
    "startingBalance": "20000.00",
    "endingBalance": "20700.00",
    "lowBalanceThreshold": "5000.00",
    "thresholdSource": "default",
    "minimumBalance": "20100.00",
    "minimumBalanceDate": "2026-12-04",
    "firstLowBalanceDate": null,
    "balance": {
      "startingBalance": "20000.00",
      "accounts": [
        { "accountId": "00000000-0000-0000-0000-000000000011", "name": "Example savings", "enteredBalance": "20000.00", "balanceAsOf": "2026-12-03", "balanceToday": "20000.00", "isStale": false }
      ],
      "accountsWithoutBalance": [],
      "unassignedTransactionCount": 0,
      "staleCount": 0
    },
    "daily": [
      { "date": "2026-12-04", "inflow": "100.00", "outflow": "0.00", "balance": "20100.00" },
      { "date": "2026-12-05", "inflow": "100.00", "outflow": "0.00", "balance": "20200.00" },
      { "date": "2026-12-06", "inflow": "100.00", "outflow": "0.00", "balance": "20300.00" },
      { "date": "2026-12-07", "inflow": "100.00", "outflow": "0.00", "balance": "20400.00" },
      { "date": "2026-12-08", "inflow": "100.00", "outflow": "0.00", "balance": "20500.00" },
      { "date": "2026-12-09", "inflow": "100.00", "outflow": "0.00", "balance": "20600.00" },
      { "date": "2026-12-10", "inflow": "100.00", "outflow": "0.00", "balance": "20700.00" }
    ],
    "alerts": [],
    "disclaimer": "Estimates based on your recorded transactions and tracked recurring payments; not financial advice."
  },
  "results": [
    {
      "scenario": {
        "kind": "emergency_expense",
        "amount": "1000.00",
        "date": "2026-12-06"
      },
      "projected": {
        "asOf": "2026-12-03",
        "algorithmVersion": "forecast-1.0",
        "days": 7,
        "startingBalance": "20000.00",
        "endingBalance": "19700.00",
        "lowBalanceThreshold": "5000.00",
        "thresholdSource": "default",
        "minimumBalance": "19300.00",
        "minimumBalanceDate": "2026-12-06",
        "firstLowBalanceDate": null,
        "balance": {
          "startingBalance": "20000.00",
          "accounts": [
            { "accountId": "00000000-0000-0000-0000-000000000011", "name": "Example savings", "enteredBalance": "20000.00", "balanceAsOf": "2026-12-03", "balanceToday": "20000.00", "isStale": false }
          ],
          "accountsWithoutBalance": [],
          "unassignedTransactionCount": 0,
          "staleCount": 0
        },
        "daily": [
          { "date": "2026-12-04", "inflow": "100.00", "outflow": "0.00", "balance": "20100.00" },
          { "date": "2026-12-05", "inflow": "100.00", "outflow": "0.00", "balance": "20200.00" },
          { "date": "2026-12-06", "inflow": "100.00", "outflow": "1000.00", "balance": "19300.00" },
          { "date": "2026-12-07", "inflow": "100.00", "outflow": "0.00", "balance": "19400.00" },
          { "date": "2026-12-08", "inflow": "100.00", "outflow": "0.00", "balance": "19500.00" },
          { "date": "2026-12-09", "inflow": "100.00", "outflow": "0.00", "balance": "19600.00" },
          { "date": "2026-12-10", "inflow": "100.00", "outflow": "0.00", "balance": "19700.00" }
        ],
        "alerts": [],
        "disclaimer": "Estimates based on your recorded transactions and tracked recurring payments; not financial advice."
      },
      "delta": {
        "endingBalance": "-1000.00",
        "minimumBalance": "-800.00"
      }
    },
    {
      "scenario": {
        "kind": "income_loss",
        "startDate": "2026-12-06"
      },
      "projected": {
        "asOf": "2026-12-03",
        "algorithmVersion": "forecast-1.0",
        "days": 7,
        "startingBalance": "20000.00",
        "endingBalance": "20200.00",
        "lowBalanceThreshold": "5000.00",
        "thresholdSource": "default",
        "minimumBalance": "20100.00",
        "minimumBalanceDate": "2026-12-04",
        "firstLowBalanceDate": null,
        "balance": {
          "startingBalance": "20000.00",
          "accounts": [
            { "accountId": "00000000-0000-0000-0000-000000000011", "name": "Example savings", "enteredBalance": "20000.00", "balanceAsOf": "2026-12-03", "balanceToday": "20000.00", "isStale": false }
          ],
          "accountsWithoutBalance": [],
          "unassignedTransactionCount": 0,
          "staleCount": 0
        },
        "daily": [
          { "date": "2026-12-04", "inflow": "100.00", "outflow": "0.00", "balance": "20100.00" },
          { "date": "2026-12-05", "inflow": "100.00", "outflow": "0.00", "balance": "20200.00" },
          { "date": "2026-12-06", "inflow": "0.00", "outflow": "0.00", "balance": "20200.00" },
          { "date": "2026-12-07", "inflow": "0.00", "outflow": "0.00", "balance": "20200.00" },
          { "date": "2026-12-08", "inflow": "0.00", "outflow": "0.00", "balance": "20200.00" },
          { "date": "2026-12-09", "inflow": "0.00", "outflow": "0.00", "balance": "20200.00" },
          { "date": "2026-12-10", "inflow": "0.00", "outflow": "0.00", "balance": "20200.00" }
        ],
        "alerts": [],
        "disclaimer": "Estimates based on your recorded transactions and tracked recurring payments; not financial advice."
      },
      "delta": {
        "endingBalance": "-500.00",
        "minimumBalance": "0.00"
      }
    }
  ],
  "disclaimer": "Starting cash is estimated from user-entered snapshots and recorded account activity. Baseline and scenario cash are projections, not bank balances or financial advice. The model does not account for tax changes, borrowing, investment returns, or changes in spending behavior."
}
~~~

## Digital Twin

### `POST /api/v1/simulations/what-if`

Bearer required. No query parameters. Supply `months` (1–3) and 1–12
`adjustments` with `kind` (`extra_income` or `extra_expense`), positive `amount`, and
`date` inside the next requested complete calendar months (IST). Each adjustment happens once.

`basis.actualMonthToDate` aggregates recorded transactions, while `basis.balance` carries
entered balance snapshots and their estimated roll-forward. `baseline` is the existing
unadjusted monthly estimate, and `projected` is the hypothetical result. `delta` is
projected minus baseline. Monthly income, expenses, and investments are calculated from the
monthly forecast plus adjustments. Month-end cash comes from the daily projection with its
existing paise rounding. A dated adjustment affects later closing balances even if it has
no effect on those later months' flow totals.

`basis.balanceLedgerStart` gives the start of the loaded ledger window.
`basis.hasSnapshotsBeforeLedger` warns that some starting cash estimates may omit activity.
Without an eligible balance, the endpoint still returns monthly flows, with
`projectedClosingBalance` null in baseline, projected, and delta. Demo records are excluded.
The read-only session and owner scoping are the same as for Stress Test. The API does not
store scenarios, apply account changes, or write transactions.

Errors: `401 NOT_AUTHENTICATED`, `422 VALIDATION_ERROR`, `422 UNKNOWN_QUERY_PARAMETER`,
`422 SIMULATION_AMOUNT_OUT_OF_RANGE`, and shared database errors.

Request

~~~json
{
  "months": 1,
  "adjustments": [
    { "kind": "extra_income", "amount": "5000.00", "date": "2027-01-15" }
  ]
}
~~~

`200 OK`

~~~json
{
  "asOf": "2026-12-03",
  "algorithmVersion": "simulations-1.0",
  "horizonMonths": 1,
  "adjustments": [
    { "kind": "extra_income", "amount": "5000.00", "date": "2027-01-15" }
  ],
  "basis": {
    "historyMonths": [
      "2026-11"
    ],
    "confidence": {
      "level": "low",
      "checks": [
        { "code": "history_months", "met": false, "message": "1 of the last 3 full months have transactions (needs 3)." },
        { "code": "recurring_coverage", "met": false, "message": "No expenses last month to compare." },
        { "code": "regular_income", "met": false, "message": "Not enough months of income to judge regularity." }
      ]
    },
    "balance": {
      "startingBalance": "20000.00",
      "accounts": [
        { "accountId": "00000000-0000-0000-0000-000000000011", "name": "Example savings", "enteredBalance": "20000.00", "balanceAsOf": "2026-12-03", "balanceToday": "20000.00", "isStale": false }
      ],
      "accountsWithoutBalance": [],
      "unassignedTransactionCount": 0,
      "staleCount": 0
    },
    "actualMonthToDate": {
      "income": "0.00",
      "expenses": "0.00",
      "investments": "0.00",
      "month": "2026-12"
    },
    "balanceLedgerStart": "2026-06-01",
    "hasSnapshotsBeforeLedger": false
  },
  "months": [
    {
      "month": "2027-01",
      "baseline": {
        "income": "3100.00",
        "expenses": "0.00",
        "investments": "0.00",
        "netSurplus": "3100.00",
        "cashAfterInvestments": "3100.00",
        "projectedClosingBalance": "25900.00"
      },
      "projected": {
        "income": "8100.00",
        "expenses": "0.00",
        "investments": "0.00",
        "netSurplus": "8100.00",
        "cashAfterInvestments": "8100.00",
        "projectedClosingBalance": "30900.00"
      },
      "delta": {
        "income": "5000.00",
        "expenses": "0.00",
        "investments": "0.00",
        "netSurplus": "5000.00",
        "cashAfterInvestments": "5000.00",
        "projectedClosingBalance": "5000.00"
      }
    }
  ],
  "disclaimer": "Starting cash is estimated from user-entered snapshots and recorded account activity. Baseline and scenario cash are projections, not bank balances or financial advice. The model does not account for tax changes, borrowing, investment returns, or changes in spending behavior."
}
~~~


## Other planned work

| Phase | Endpoints |
|---|---|
| later in 1.x | Custom categories, goals CRUD |
| 2 (M1) | Rejecting a recurring candidate (awaiting a migration). The dashboard's `upcomingBills` is switched on in M6 (dashboard v0.4). |
| 2 | `GET /health-score/history`, dismissing leaks |
| 3 | Forecasts beyond 3 months, scenario catalog and saved simulation history |
| 4 | `POST /copilot/chat`, `GET /copilot/conversations` |

## Changelog

| Date | Change |
|---|---|
| 2026-12-03 | **Batch 4:** Added read-only Stress Test, independent scenario comparison, and Digital Twin endpoints. Existing forecast response shapes are unchanged. |
| 2026-12-03 | **Batch 3:** Implemented owner-scoped CSV preview, confirmation and history. Added statement-import migration `0004`, applied and verified on disposable PostgreSQL. |
| 2026-12-03 | **Contract v0.5:** current auth and financial routes, Batch 1.1 dataset rules and test status, plus proposals for CSV statement import, Stress Test and Digital Twin. Existing wire shapes are unchanged. |
| 2026-12-02 | **Dashboard contract v0.4 (`dashboard-1.1`), additive, awaiting Sahil's sign-off:** `availability.reasons`; real `healthScore` (M5), `upcomingBills` / `upcomingBillsTotal` (M1) and `leaks` / `leaksMonthlyTotal` (M3, actual costs only); `leaks[].basis`. v0.3 figures unchanged. |
| 2026-12-02 | **Phase 2 M4 + M5 (forecasting, health score), additive:** `GET /api/v1/forecast`, `GET /api/v1/forecast/cashflow`, `GET /api/v1/health-score`; error code `BALANCE_REQUIRED`. No database change. |
| 2026-12-02 | **Phase 2 M2 + M3 (budgets, spending insights), additive:** `GET`/`POST /api/v1/budgets`, `PATCH`/`DELETE /api/v1/budgets/{id}`, `GET /api/v1/budgets/recommendations`, `GET /api/v1/insights/spending`, `/insights/leaks`, `/insights/alerts`, `/insights/summary`; error codes `BUDGET_NOT_FOUND`, `BUDGET_ALREADY_EXISTS`, `CATEGORY_NOT_EXPENSE`; `INVALID_MONTH` also used for `month`. No database change. |
| 2026-12-02 | **Phase 2 M1 (recurring payments), additive:** `GET`/`POST /api/v1/recurring`, `PATCH`/`DELETE /api/v1/recurring/{id}`, `GET /api/v1/recurring/candidates`, `POST /api/v1/recurring/candidates/confirm`, `GET /api/v1/recurring/upcoming`; shared alert shape; error codes `RECURRING_NOT_FOUND`, `CANDIDATE_NOT_FOUND`, `RECURRING_ALREADY_TRACKED`, `INVALID_SCHEDULE`, `DATA_CONFLICT`. No database change. |
| 2026-12-02 | **Phase 2 M0 (contract v0.2), additive:** `GET`/`PUT /api/v1/profile`; `POST /api/v1/accounts` and `PATCH /api/v1/accounts/{id}`; `currentBalance` and `balanceAsOf` appended to the account object (also in `GET /accounts`); new error code `NEGATIVE_BALANCE_NOT_ALLOWED`; new system category `bank_charges` (33 in total). No existing field changed. Requires database migration `0003`. |
| 2026-12-02 | **Dashboard overview (contract v0.3):** `GET /api/v1/dashboard/overview` implemented, with `thisMonth.investments`, `netSurplusThisMonth` (before investments), `changeVsLastMonth`, and `availability` flags; health score, upcoming bills and leaks are not available yet. Category `share` wording changed: shares sum to **approximately** 1 (rounding), no longer documented as exactly 1. |
| 2026-12-02 | **Wire format v1.1 (breaking):** every JSON key and query parameter is now camelCase; `savingsRate` and category `share` (renamed from `share_percent`) are numeric ratios 0–1 instead of percent strings; unknown query parameters return `422 UNKNOWN_QUERY_PARAMETER`; `algorithmVersion` is `1.1`. Money is unchanged (2-place decimal strings). |
| 2026-12-02 | Phase 1: transactions CRUD with pagination/filters, categories, accounts, analytics (summary, categories, trends), dev-only demo data. |
| 2026-12-02 | Phase 0: conventions, error envelope, health, register/login/me. |
