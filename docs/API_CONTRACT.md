# PaisaPilot API contract

Audience: frontend (Sahil). Status: **Phase 1** (financial data foundation) plus the dashboard
overview (contract v0.3) and **Phase 2 M0** (profile, account create/edit and balances; M0
contract v0.2), wire format v1.1.
Everything documented here is implemented. Endpoints under **Planned** may still change.
Frontend migration notes: [`FRONTEND_INTEGRATION.md`](FRONTEND_INTEGRATION.md).

Live interactive docs: `http://localhost:8000/docs` · OpenAPI JSON: `/openapi.json`
(you can generate TypeScript types from it, e.g. with `openapi-typescript`).

> **Where the example numbers come from.** Analytics and transaction examples below were
> produced by the real backend code (`python -m scripts.contract_examples`) over the
> deterministic demo dataset as of 2 Dec 2026. Load the same demo data into your own account
> (see [Demo data](#demo-data-development-only)) and you will get these exact figures for
> November 2026.

## Conventions

| Topic | Rule |
|---|---|
| Base URL | `http://localhost:8000/api/v1` in development (`/healthz` and `/readyz` are at the root). |
| **Key style** | **camelCase** for every JSON key in requests and responses (`txnType`, `totalItems`) and for every query parameter (`?dateFrom=…&pageSize=…`). Request bodies with snake_case keys are rejected with `422`. |
| Unknown inputs | Unknown body keys → `422 VALIDATION_ERROR`. Unknown query parameters → `422 UNKNOWN_QUERY_PARAMETER` (so a typo can never silently return the wrong data). |
| Auth | `Authorization: Bearer <accessToken>` from `POST /auth/login`. No cookies. Every Phase 1 endpoint except register/login requires it. |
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

| Code | Status | Meaning |
|---|---|---|
| `VALIDATION_ERROR` | 422 | Request body/query failed validation (see `details`) |
| `UNKNOWN_QUERY_PARAMETER` | 422 | A query parameter the endpoint doesn't accept (often a snake_case name) |
| `NOT_AUTHENTICATED` | 401 | Missing, invalid or expired token |
| `INVALID_CREDENTIALS` | 401 | Wrong email or password (deliberately identical for both) |
| `EMAIL_ALREADY_REGISTERED` | 409 | Registration with an existing email |
| `NOT_FOUND` | 404 | Unknown route |
| `TRANSACTION_NOT_FOUND` | 404 | No such transaction **for this user** (another user's ID looks identical to a missing one) |
| `CATEGORY_NOT_FOUND` | 404 | `categoryId` is neither a system category nor one of yours |
| `ACCOUNT_NOT_FOUND` | 404 | `accountId` (or the account in `PATCH /accounts/{id}`) is not one of your accounts |
| `CATEGORY_TYPE_MISMATCH` | 422 | Category `kind` doesn't match `txnType`; `details` has both |
| `NEGATIVE_BALANCE_NOT_ALLOWED` | 422 | A negative `currentBalance` on an account that is not `credit_card` or `loan`; `details` has `accountType` and `currentBalance` |
| `INVALID_DATE_RANGE` | 422 | `dateFrom` is after `dateTo` |
| `DATE_RANGE_TOO_LARGE` | 422 | Analytics range longer than 731 days |
| `INVALID_MONTH` | 422 | `endMonth` is malformed or in the future |
| `CONFIRMATION_REQUIRED` | 422 | Demo reset without the exact confirmation phrase |
| `DEMO_DATA_EXISTS` | 409 | Demo data already loaded; reset needed |
| `USER_HAS_REAL_DATA` | 409 | Demo data refused because the account has real data |
| `DATABASE_NOT_CONFIGURED` | 503 | Server has no database configured |
| `DATABASE_UNAVAILABLE` | 503 | Database unreachable |
| `INTERNAL_ERROR` | 500 | Unexpected server error |

---

## Health

### `GET /healthz`
Liveness. No auth, no database. `200 {"status": "ok", "version": "0.1.0"}`

### `GET /readyz`
Readiness: checks the database. `200 {"status": "ok", "database": "ok"}` or a `503` envelope.

---

## Auth

### `POST /api/v1/auth/register`
Creates an account. Does **not** log in.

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
```json
{ "email": "asha@example.in", "password": "Sahi-Password-2026" }
```
`200 OK`:
```json
{ "accessToken": "eyJhbGciOiJIUzI1NiIs...", "tokenType": "bearer", "expiresIn": 3600 }
```
Errors: `401 INVALID_CREDENTIALS`, `422 VALIDATION_ERROR`.

### `GET /api/v1/auth/me`
Returns the current user (same shape as register's response). Errors: `401 NOT_AUTHENTICATED`.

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

### `PATCH /api/v1/accounts/{id}`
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

Errors: `404 ACCOUNT_NOT_FOUND` when the ID is unknown **or belongs to another user** (the two
are indistinguishable).

### Account errors (`POST` and `PATCH`)

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | Missing, invalid or expired token |
| 404 | `ACCOUNT_NOT_FOUND` | `PATCH` only: no such account for this user |
| 422 | `VALIDATION_ERROR` | A field rule or the balance pair rule failed; also a malformed `{id}` |
| 422 | `NEGATIVE_BALANCE_NOT_ALLOWED` | Negative balance on a type other than `credit_card` / `loan` |
| 422 | `UNKNOWN_QUERY_PARAMETER` | Any query parameter is sent |
| 503 | `DATABASE_UNAVAILABLE` / `DATABASE_NOT_CONFIGURED` | Database unreachable |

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
| `exists` | boolean | `false` | Response only: `false` until the first `PUT` |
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
Always `200`. Before the first `PUT` it returns the defaults with `exists: false` and `null`
timestamps; nothing is saved by a `GET`.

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
| 503 | `DATABASE_UNAVAILABLE` / `DATABASE_NOT_CONFIGURED` | Database unreachable |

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
| `accountId` | no | One of your accounts |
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

### `GET /api/v1/transactions/{id}`
`200` with the transaction object, or `404 TRANSACTION_NOT_FOUND`.

### `PATCH /api/v1/transactions/{id}`
Partial update: send only fields to change. Same rules as create. `merchant`, `categoryId`,
`accountId`, `reference` and `notes` can be cleared with `null`; the other fields cannot be
`null`. Category/type consistency is checked on the **result**, so changing `txnType` usually
needs a matching `categoryId` (or `null`) in the same request.

```json
{ "amount": "700.50", "notes": "split with Rohan", "categoryId": null }
```
`200` with the updated object. Errors: `404 TRANSACTION_NOT_FOUND | CATEGORY_NOT_FOUND |
ACCOUNT_NOT_FOUND`, `422 VALIDATION_ERROR | CATEGORY_TYPE_MISMATCH`.

### `DELETE /api/v1/transactions/{id}`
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
Everything the dashboard shows, in one call (contract v0.3). Implemented.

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
| `availability.healthScore` | boolean | `false` until Phase 2 |
| `availability.upcomingBills` | boolean | `false` until real users can manage recurring payments through the API (for **all** users, demo accounts included) |
| `availability.leaks` | boolean | `false` until Phase 2 |
| `healthScore` | object \| `null` | Always `null` until Phase 2. Future shape: `{score: 0–100, band: "critical"\|"fragile"\|"steady"\|"strong", changeFromLastMonth: integer\|null, factors: [{id, label, score, note}]}` |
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
| `upcomingBills[]` | array | Always `[]` while `availability.upcomingBills` is `false` |
| `upcomingBillsTotal` | money \| `null` | `null` while `availability.upcomingBills` is `false` |
| `leaks[]` | array | Always `[]` until Phase 2 |
| `leaksMonthlyTotal` | money \| `null` | `null` until Phase 2 |
| `algorithmVersion` | string | `"dashboard-1.0"` |

Money values are 2-decimal strings; ratios are JSON numbers rounded half-up to 4 decimals
(`0.454` is the same as `0.4540`).

**Future upcoming bill shape** (not returned while `availability.upcomingBills` is `false`):
`{id: "<recurringPaymentId>:<dueDate>", recurringPaymentId, name, kind: "rent"|"emi"|"sip"|"bill"|"subscription"|"insurance"|"other", dueDate, amount, amountIsEstimate, status: "overdue"|"due_soon"|"scheduled"}`.
Status rules when enabled: `overdue` = due date passed and no linked payment; `due_soon` =
due between today and today + 7 (inclusive); `scheduled` = due between today + 8 and
today + 30.

**Future money leak shape** (Phase 2): `{id, title, description, kind: "subscription"|"fees"|"interest"|"duplicate"|"other", estimatedMonthlyLoss}`.

#### Empty states

| Situation | Response | Suggested display |
|---|---|---|
| Bills not available (all users in v1) | `upcomingBills: []`, `upcomingBillsTotal: null`, `availability.upcomingBills: false` | "Upcoming payments are coming soon", **not** "no payments due" |
| Leaks not built yet | `leaks: []`, `leaksMonthlyTotal: null`, `availability.leaks: false` | "Leak detection is coming soon" |
| Health score not built yet | `healthScore: null`, `availability.healthScore: false` | "Health score is coming soon" |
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
  "availability": { "healthScore": false, "upcomingBills": false, "leaks": false },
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
  "algorithmVersion": "dashboard-1.0"
}
```

#### Errors

| Status | `code` | When |
|---|---|---|
| 401 | `NOT_AUTHENTICATED` | No token, or an invalid or expired one (also sends `WWW-Authenticate: Bearer`). Clear the cookie and go to `/login`. |
| 422 | `UNKNOWN_QUERY_PARAMETER` | Any query parameter is sent |
| 503 | `DATABASE_UNAVAILABLE` / `DATABASE_NOT_CONFIGURED` | Database unreachable. Show "service is starting, try again". |
| 500 | `INTERNAL_ERROR` | Unexpected failure |

```json
{ "error": { "code": "NOT_AUTHENTICATED", "message": "Invalid or expired token", "details": null } }
```
```json
{ "error": { "code": "UNKNOWN_QUERY_PARAMETER", "message": "Unknown query parameter(s): month", "details": { "unknown": ["month"], "allowed": [] } } }
```

Display labels for these fields are in [`FRONTEND_INTEGRATION.md`](FRONTEND_INTEGRATION.md).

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

## Planned (not implemented; shapes subject to change)

| Phase | Endpoints |
|---|---|
| later in 1.x | Custom categories, goals and budgets CRUD, recurring payments CRUD (which turns on dashboard `upcomingBills`), `POST /transactions/import` (CSV) |
| 2 | `GET /health-score`, `GET /health-score/history`, `GET /leaks`, `PATCH /leaks/{id}`, `GET /calendar?month=YYYY-MM` + events CRUD |
| 3 | `GET /forecast?months=6`, `GET /stress-test/scenarios`, `POST /stress-test`, `POST /simulations/what-if`, `GET /simulations/{id}` |
| 4 | `POST /copilot/chat`, `GET /copilot/conversations` |

## Changelog

| Date | Change |
|---|---|
| 2026-12-02 | **Phase 2 M0 (contract v0.2), additive:** `GET`/`PUT /api/v1/profile`; `POST /api/v1/accounts` and `PATCH /api/v1/accounts/{id}`; `currentBalance` and `balanceAsOf` appended to the account object (also in `GET /accounts`); new error code `NEGATIVE_BALANCE_NOT_ALLOWED`; new system category `bank_charges` (33 in total). No existing field changed. Requires database migration `0003`. |
| 2026-12-02 | **Dashboard overview (contract v0.3):** `GET /api/v1/dashboard/overview` implemented, with `thisMonth.investments`, `netSurplusThisMonth` (before investments), `changeVsLastMonth`, and `availability` flags; health score, upcoming bills and leaks are not available yet. Category `share` wording changed: shares sum to **approximately** 1 (rounding), no longer documented as exactly 1. |
| 2026-12-02 | **Wire format v1.1 (breaking):** every JSON key and query parameter is now camelCase; `savingsRate` and category `share` (renamed from `share_percent`) are numeric ratios 0–1 instead of percent strings; unknown query parameters return `422 UNKNOWN_QUERY_PARAMETER`; `algorithmVersion` is `1.1`. Money is unchanged (2-place decimal strings). |
| 2026-12-02 | Phase 1: transactions CRUD with pagination/filters, categories, accounts, analytics (summary, categories, trends), dev-only demo data. |
| 2026-12-02 | Phase 0: conventions, error envelope, health, register/login/me. |
