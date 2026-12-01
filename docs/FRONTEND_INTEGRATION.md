# Frontend ↔ backend integration notes

For: Sahil (frontend) · From: Madhav (backend) · Date: 2026-12-02
Contract: [`API_CONTRACT.md`](API_CONTRACT.md) (wire format v1.1)

This compares the frontend on `origin/main` (commit `e7c947d`, "Add PaisaPilot frontend") with
the backend on `backend/core`. **The backend team has not changed any `frontend/` files.**
Everything under "Needed on the frontend" is a suggestion for Sahil to make.

## Already compatible

| Frontend | Backend |
|---|---|
| `config.apiBaseUrl` default `http://localhost:8000/api/v1` | Same base path |
| Next dev server on `localhost:3000` | Allowed by the default `CORS_ORIGINS` |
| camelCase keys in `types/finance.ts` | All JSON keys and query params are camelCase |
| `savingsRate` and `share` as ratios 0–1; `formatPercent(ratio)` | Ratios 0–1 as JSON numbers (4 decimals) |
| `YearMonth` `"YYYY-MM"`, `IsoDate` `"YYYY-MM-DD"`; dates formatted in UTC | Same formats |
| Enum values like `"due_soon"` | Backend enum values are snake_case strings too |

## Needed on the frontend

1. **Money type: `Rupees = number` → `string`.**
   - The backend sends money as decimal strings like `"85732.47"` (agreed backend decision #7).
   - Suggested change: `export type Rupees = string; // INR decimal string, exactly 2 places`
   - The TypeScript compiler will then flag the places that do arithmetic on money:
     - `month-summary-card.tsx`: `income - expenses`. Use the backend's `netSavings` instead.
     - `upcoming-bills.tsx`: `reduce(... + b.amount)`. Ask the backend for a total.
     - `leak-highlights.tsx`: `reduce(... + l.estimatedMonthlyLoss)`. Same: ask the backend for a total.
   - Chart scaling and sorting (`cashflow-chart.tsx`, `spending-breakdown.tsx`) can use `Number(x)`, because it's display-only.
   - `formatINR` can accept a string and call `Number()` for display.
   - Mocks in `mocks/dashboard.ts` need string amounts.

2. **Error body.**
   - `client.ts` assumes FastAPI's default `{detail: …}`. The backend sends `{"error": {"code", "message", "details"}}`.
   - Suggestion: put `body?.error?.code` and `body?.error?.message` on `ApiError`, and branch on `code`.

3. **DELETE returns `204 No Content`.**
   - `apiFetch` always calls `response.json()`, which throws on an empty body.
   - Suggestion: `if (response.status === 204) return undefined as T;`

4. **Auth header.**
   - Every Phase 1 endpoint except register/login needs `Authorization: Bearer <accessToken>`.
   - `(app)/layout.tsx` already notes "Auth, when added, hooks in here".
   - Login returns `{accessToken, tokenType, expiresIn}`. A `401` means sending the user back to login.

5. **JSON requests.** For POST/PATCH, send `Content-Type: application/json` (CORS allows it).

6. **Query parameters must be camelCase** (`dateFrom`, `pageSize`, `categoryId`, ...).
   - Unknown ones are rejected with `422 UNKNOWN_QUERY_PARAMETER`, never silently ignored.

7. **Timeout.** Neon may take a few seconds to wake after a period of no use. Keep the 10 s timeout, but show a retry state on timeout.

## Dashboard: `GET /dashboard/overview` does not exist yet

`services/dashboard.ts` expects one aggregate call. The data available today maps like this:

| `DashboardOverview` field | Available now from | Gap |
|---|---|---|
| `asOf` | today (IST) | none |
| `thisMonth` `{month, income, expenses, savingsRate}` | `GET /analytics/summary` (`totalIncome`, `totalExpenses`, `savingsRate`) | Key names differ; `month` must be derived |
| `cashflow[]` `{month, income, expenses}` | `GET /analytics/trends` (`months[]` has these plus more) | none (money as strings) |
| `spendingByCategory[]` `{category, amount, share, changeVsLastMonth}` | `GET /analytics/categories` (`name`, `total`, `share`) | `changeVsLastMonth` isn't calculated yet |
| `healthScore` | Phase 2 | Not available yet |
| `upcomingBills[]` | Phase 2 (calendar). Recurring payments with `nextDueDate` already exist in the database | No endpoint yet |
| `leaks[]` | Phase 2 (leak detector) | Not available yet |

**Proposal (needs Madhav's approval before it is built):** add `GET /api/v1/dashboard/overview`
in Phase 1.x, returning exactly the `DashboardOverview` shape, with:
- money as strings
- `changeVsLastMonth` calculated in the backend (ratio; `null` when last month was 0)
- `healthScore: null`, `leaks: []` and `upcomingBills: []` until Phase 2 fills them in
- totals included where the UI currently adds numbers itself (e.g. `upcomingBillsTotal`), so the frontend never does money arithmetic

To agree first:
- whether nullable `healthScore` is OK for the UI
- the exact names of the added total fields

## Suggested message to Sahil

> Hi Sahil, the backend API contract is in `docs/API_CONTRACT.md` on `backend/core` (not pushed
> yet; Madhav will share). Keys are camelCase like your types, and ratios are 0–1 like yours. Three things
> on your side when you switch off mocks: (1) money comes as decimal strings, so `Rupees` should
> become `string` and money arithmetic should go away (we'll send totals); (2) errors are
> `{error: {code, message, details}}`, not `{detail}`; (3) DELETE returns 204 with no body.
> All endpoints need `Authorization: Bearer <accessToken>`. `/dashboard/overview` isn't built
> yet. Proposal and field mapping are in `docs/FRONTEND_INTEGRATION.md`. Can you confirm that
> `healthScore: null` until Phase 2 works for your UI?
