# Frontend ↔ backend integration notes

For: Sahil (frontend) · From: Madhav (backend) · Updated: 2026-12-02
Contract: [`API_CONTRACT.md`](API_CONTRACT.md) (wire format v1.1, dashboard contract v0.3)

This compares the frontend (merged into `backend/core` from `origin/main` `e7c947d`) with the
backend. **The backend team has not changed any `frontend/` files.** Everything under "Needed on
the frontend" is for Sahil to make.

## Already compatible

| Frontend | Backend |
|---|---|
| `config.apiBaseUrl` default `http://localhost:8000/api/v1` | Same base path |
| Next dev server on `localhost:3000` | Allowed by the default `CORS_ORIGINS` |
| camelCase keys in `types/finance.ts` | All JSON keys and query params are camelCase |
| `savingsRate` and `share` as ratios; `formatPercent(ratio)` | Ratios as JSON numbers (4 decimals) |
| `YearMonth` `"YYYY-MM"`, `IsoDate` `"YYYY-MM-DD"`; dates formatted in UTC | Same formats |
| Enum values like `"due_soon"` | Backend enum values are snake_case strings too |
| `services/dashboard.ts` calls `GET /dashboard/overview` | **Implemented** (see below) |

## Dashboard: `GET /api/v1/dashboard/overview` is implemented

Full definition, example and errors: [API_CONTRACT.md → Dashboard](API_CONTRACT.md#dashboard).

### TypeScript interface (contract v0.3)

Suggested replacement for the dashboard types in `frontend/src/types/finance.ts`:

```ts
/** INR amount as a decimal string with exactly 2 places, e.g. "65517.40". Never do arithmetic on it. */
export type Rupees = string;
/** Ratio rounded to 4 decimals: 0.2856 = 28.56 %. */
export type Ratio = number;
export type IsoDate = string;   // "YYYY-MM-DD"
export type YearMonth = string; // "YYYY-MM"

export type HealthBand = "critical" | "fragile" | "steady" | "strong";
export interface HealthFactor { id: string; label: string; score: number; note: string }
/** Phase 2 — always null in v1. */
export interface HealthScore {
  score: number;
  band: HealthBand;
  changeFromLastMonth: number | null;
  factors: HealthFactor[];
}

export interface MonthSummary {
  month: YearMonth;
  income: Rupees;
  /** Non-investment expenses month to date. Excludes investments (incl. SIP) and transfers. */
  expenses: Rupees;
  /** Investment outflows month to date (SIP, stocks, FD, PPF/EPF/NPS, gold).
   *  Not part of `expenses`; NOT subtracted from netSurplusThisMonth. Label: "Invested this month". */
  investments: Rupees;
  /** netSurplusThisMonth ÷ income (before investments). null when income is 0; may be negative;
   *  never above 1. A surplus rate, not "cash saved". */
  savingsRate: Ratio | null;
}

export interface CashflowPoint {
  month: YearMonth;
  income: Rupees;
  /** Non-investment expenses; excludes investments and transfers. */
  expenses: Rupees;
}

export interface CategorySpend {
  categoryId: string | null;           // null = "Uncategorised"; use as React key
  category: string;
  amount: Rupees;
  /** 0–1, rounded to 4 decimals. Shares sum to approximately 1 (rounding may differ slightly). */
  share: Ratio;
  /** vs. the same days last month; null when unavailable; may exceed 1 or be negative. */
  changeVsLastMonth: Ratio | null;
}

export type BillStatus = "overdue" | "due_soon" | "scheduled";
export type BillKind = "rent" | "emi" | "sip" | "bill" | "subscription" | "insurance" | "other";
/** Future — not returned while availability.upcomingBills is false. */
export interface UpcomingBill {
  id: string;
  recurringPaymentId: string;
  name: string;
  kind: BillKind;
  dueDate: IsoDate;
  amount: Rupees;
  amountIsEstimate: boolean;
  status: BillStatus;
}

export type LeakKind = "subscription" | "fees" | "interest" | "duplicate" | "other";
/** Phase 2 — leaks is always [] in v1. */
export interface MoneyLeak {
  id: string; title: string; description: string; kind: LeakKind;
  estimatedMonthlyLoss: Rupees;
}

export interface DashboardAvailability {
  healthScore: boolean;   // false until Phase 2
  upcomingBills: boolean; // false until recurring-payment APIs exist
  leaks: boolean;         // false until Phase 2
}

export interface DashboardOverview {
  asOf: IsoDate;
  currency: "INR";
  availability: DashboardAvailability;
  healthScore: HealthScore | null;
  thisMonth: MonthSummary;
  /** thisMonth.income − thisMonth.expenses. Investments are NOT subtracted.
   *  Surplus before investments — NOT cash remaining. May be negative. */
  netSurplusThisMonth: Rupees;
  cashflow: CashflowPoint[];           // exactly 6, oldest → newest
  spendingByCategory: CategorySpend[];
  upcomingBills: UpcomingBill[];       // [] while unavailable
  upcomingBillsTotal: Rupees | null;   // null while unavailable
  leaks: MoneyLeak[];                  // [] until Phase 2
  leaksMonthlyTotal: Rupees | null;    // null until Phase 2
  algorithmVersion: string;
}
```

### Nullable and signed fields

| Field | When it's `null` or unusual | Suggested handling |
|---|---|---|
| `healthScore` | Always `null` until Phase 2 | "Health score is coming soon" card. `health-score-card.tsx:9` reads `health.band`, so it will crash on `null` without a guard. |
| `thisMonth.savingsRate` | `null` when income is 0; negative when overspending | Show "—" for `null` (not `formatPercent(null)` = "0%") |
| `netSurplusThisMonth` | Negative when spending exceeds income | "Spending exceeded income by ₹…" in the loss colour, not green |
| `spendingByCategory[].changeVsLastMonth` | `null` when last month had no spending in that category; can exceed 1 | "New this month" for `null` (not "No change"); show values above 100 % as they are |
| `spendingByCategory[].categoryId` | `null` for "Uncategorised" | Use `categoryId ?? "uncategorised"` as the React key |
| `upcomingBillsTotal`, `leaksMonthlyTotal` | `null` while the feature is unavailable | Don't show a total |

### Availability handling

Check `availability` before deciding what an empty list means:

| `availability.x` | List | Show |
|---|---|---|
| `false` | `[]` | "Coming soon" (the feature isn't built yet) |
| `true` | `[]` | "Nothing to show" (e.g. "No payments due in the next 30 days", "No money leaks found") |
| `true` | non-empty | The list, and the backend's total |

In v1 all three flags are `false` for every user, demo accounts included.

### Labels (D15, approved)

| Field | Use | Avoid |
|---|---|---|
| `netSurplusThisMonth` | **"Surplus before investments"** or **"Income minus spending"** | "Saved", "Savings", "Cash left" |
| `thisMonth.savingsRate` | **"X% of income not spent"** or **"Surplus rate"** | "of your income saved" |
| `thisMonth.investments` | **"Invested this month"** (e.g. "₹15,000 invested") | Showing it as spending, or adding it to "Spent" |
| Negative `netSurplusThisMonth` | "Spending exceeded income by ₹…", in the loss colour | Green, or the word "gain" |

### Dashboard component changes

| File | Change |
|---|---|
| `types/finance.ts` | Replace the dashboard types with the interface above |
| `month-summary-card.tsx:6` | Use `netSurplusThisMonth` instead of `income - expenses` |
| `month-summary-card.tsx:7-10` | Add an "Invested" row from `thisMonth.investments` |
| `month-summary-card.tsx:31` | Change the `"Saved"` label (see Labels) |
| `month-summary-card.tsx:33` | Loss colour when negative |
| `month-summary-card.tsx:34` | "of income not spent"; handle `savingsRate: null` |
| `upcoming-bills.tsx:12` | Remove the `reduce` sum (it joins strings); use `upcomingBillsTotal`; "coming soon" when unavailable |
| `leak-highlights.tsx:7,14` | Remove the `reduce` sum; use `leaksMonthlyTotal`; "coming soon" when unavailable |
| `health-score-card.tsx:9` | Handle `healthScore: null` |
| `spending-breakdown.tsx:8,40` | `null` change means "New this month"; key by `categoryId` |
| `cashflow-chart.tsx:14-17`, `spending-breakdown.tsx:26,27,49` | Use `Number()` only for chart heights and sorting |
| `format.ts:18-19`, `amount.tsx:15` | Accept a string and call `Number()` for display only |
| `mocks/dashboard.ts` | Update to the new types (string amounts, new fields) |

## Needed on the frontend (all endpoints)

1. **Authentication (server-side).**
   - The dashboard data is fetched in an async **server component** (`dashboard-content.tsx:18`), so the token can't live in browser `localStorage`.
   - Suggested pattern:
     1. A `/login` page whose server action calls `POST /api/v1/auth/login`.
     2. Store `accessToken` in an **httpOnly, Secure, SameSite=Lax cookie** that expires after `expiresIn` (3600 s, no refresh token yet).
     3. In `apiFetch`, read the cookie with `cookies()` and send `Authorization: Bearer <accessToken>`.
     4. On `401`, clear the cookie and redirect to `/login`. Add a logout action.
   - Every endpoint except register/login requires the token. CORS isn't involved for server-side calls.

2. **Money type: `Rupees = number` → `string`.**
   - The backend sends money as decimal strings like `"85732.47"`.
   - Never add, subtract or sum money in the browser. Use the backend's totals (`netSurplusThisMonth`, `upcomingBillsTotal`, `leaksMonthlyTotal`).

3. **Error body.**
   - `client.ts:36-39` assumes FastAPI's default `{detail: …}`. The backend sends `{"error": {"code", "message", "details"}}`.
   - Put `error.code` and `error.message` on `ApiError`, and branch on `code`:
     - `401`: go to login
     - `503` (`DATABASE_UNAVAILABLE`): "service is starting, try again"
     - `422`: show field errors from `details[].field`

4. **DELETE returns `204 No Content`.** `apiFetch` (`client.ts:42`) always calls `response.json()`, which throws on an empty body. Add `if (response.status === 204) return undefined as T;`

5. **JSON requests.** For POST/PATCH, send `Content-Type: application/json` and use `JSON.stringify` on the body (camelCase keys, money as strings).

6. **Query parameters must be camelCase** (`dateFrom`, `pageSize`, `categoryId`, ...). Unknown ones are rejected with `422 UNKNOWN_QUERY_PARAMETER`, never silently ignored. The dashboard takes **no** query parameters.

7. **Timeout.** Neon may take a few seconds to wake after a period of no use. Keep the 10 s timeout, but show a retry state on timeout.

8. **Switch off mocks** (`NEXT_PUBLIC_USE_MOCKS=false` in `.env.local`) once items 1–3 and the dashboard component changes are done. The "Sample data" badge hides itself.

## Remaining integration tasks

**Sahil (frontend):**
1. Authentication with an httpOnly cookie, sending the token from the Next server, `401` → login.
2. `Rupees` → `string` and the new dashboard types; remove money arithmetic.
3. `apiFetch`: error envelope, `204` handling, `Content-Type`.
4. Dashboard component changes: nullable fields, availability, D15 labels.
5. Switch off mocks for the dashboard.
6. Later: transactions and analytics pages on the existing endpoints.

**Madhav (backend):**
1. A separate Neon `dev` branch with demo data for Sahil's local testing, with credentials shared securely (never by chat or git).
2. Later in 1.x: recurring-payment APIs, which turn on `upcomingBills`.
3. When deploying: add the production frontend origin to `CORS_ORIGINS`.

## Suggested message to Sahil

> Hi Sahil, `GET /api/v1/dashboard/overview` is implemented on `backend/core` (not pushed yet;
> Madhav will share). It returns your `DashboardOverview` shape with camelCase keys, plus a few
> agreed changes: money is a decimal string, `healthScore` is `null` until Phase 2, bills and
> leaks are empty with an `availability` flag saying "coming soon", and there's a new
> `thisMonth.investments` and `netSurplusThisMonth` (surplus *before* investments, so please
> don't label it "Saved"). The TypeScript interface, labels and a file-by-file change list are
> in `docs/FRONTEND_INTEGRATION.md`. The endpoint needs `Authorization: Bearer <accessToken>`,
> and since the dashboard fetches on the server, the token should live in an httpOnly cookie.
