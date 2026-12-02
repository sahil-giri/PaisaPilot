# Frontend ? backend integration notes

For Sahil and Madhav. [API Contract v0.5](API_CONTRACT.md) defines the wire format.
The dashboard continues to use contract v0.4.

## Current integration and local setup

- Keep the existing Next.js login, registration, sign-out, and private navigation.
  The server actions call FastAPI, and Next.js stores the JWT in an HttpOnly
  cookie. The shared server-only API client reads it and adds the bearer header
  when making private requests. Browser JavaScript should never receive the JWT.
- Private navigation and private operations check the session. A private API
  response with HTTP 401 redirects to `/login?expired=1`. Sign-out clears the
  session cookie. There is no refresh-token flow.
- The dashboard overview, accounts list, and profile read already use the live
  backend. Keep the dashboard loading, empty, and error behavior and the
  existing Phase 1 UI.
- Start FastAPI and Next.js using the project READMEs. Next.js defaults to
  `http://localhost:8000/api/v1`. Set the server-side `PAISAPILOT_API_BASE_URL`
  if the backend runs elsewhere. Calls from the Next.js server do not require
  browser CORS configuration.
- Read API errors from `error.code` in the JSON envelope. Handle HTTP 204 without
  parsing JSON. Use decimal strings for money, converting to numbers for display
  and charts as needed.

## Phase 2 route wiring

**4. `services/transactions.ts` → `GET /transactions`.**
| Frontend sends now | Must send |
|---|---|
| `q` | `search` |
| `type` (`income`/`expense`) | `txnType` (`income`, `expense`, `investment`, `transfer`) |
| `categoryId`, `dateFrom`, `dateTo`, `page`, `pageSize` | unchanged (`pageSize` ≤ 100); `categoryId` may repeat; `accountId` also accepted |

Response `{items, page, pageSize, totalItems, totalPages}`; each item:
`{id, txnType, amount, txnDate, description, merchant, category: {id, slug, name, kind, group} | null, accountId, paymentMode, reference, notes, source, recurringPaymentId, createdAt, updatedAt}`.
Map `date` ← `txnDate`, `type` ← `txnType`, `categoryId` ← `category?.id`,
`paymentMethod` ← `paymentMode` (`upi`, `debit_card`, `credit_card`, `net_banking`,
`bank_transfer`, `cash`, `auto_debit`, `cheque`, `other`; there is no `card`).
There is **no `summary`** in the list: for income/expense totals call
`GET /analytics/summary?dateFrom=…&dateTo=…` with the same dates (`totalIncome`, `totalExpenses`).
Create/edit/delete: `POST /transactions` (201), `PATCH /transactions/{id}` (200),
`DELETE /transactions/{id}` (204); body fields in API_CONTRACT.md → Transactions.

**5. `services/categories.ts` → `GET /categories`** (optional `?kind=income|expense|investment|transfer`).
Response is `{"items": [...]}`, not a bare array; each item
`{id, slug, name, kind, group, isEssential, isSystem}`. Map `label` ← `name`, `type` ← `kind`.

**6. `services/analytics.ts`.**
| Frontend calls now | Use instead |
|---|---|
| `GET /analytics/summary?months=6` | `GET /analytics/summary?dateFrom=YYYY-MM-DD&dateTo=YYYY-MM-DD` (default: this month; max 731 days; optional `merchantLimit` 1–20) |
| `GET /analytics/monthly-trends?months=6` (does not exist → 404) | `GET /analytics/trends?months=6` (1–24; optional `endMonth=YYYY-MM`) |
| `GET /analytics/categories?months=6` | `GET /analytics/categories?dateFrom=…&dateTo=…&txnType=expense` |

Responses:
- summary: `{period: {dateFrom, dateTo}, currency, totalIncome, totalExpenses, totalInvestments, totalTransfers, netSavings, netCashFlow, savingsRate, transactionCount, topMerchants: [{merchant, totalSpent, transactionCount}], algorithmVersion}`.
- trends: `{currency, months: [{month, income, expenses, investments, netSavings, netCashFlow, savingsRate}], algorithmVersion}` (an object, not a bare array).
- categories: `{period, currency, txnType, total, items: [{categoryId, slug, name, group, total, transactionCount, share}], algorithmVersion}`.

Fields the frontend computes itself from these (not served by the backend): `averageMonthlyIncome`
/`averageMonthlyExpenses` (from `trends.months`), `highestSpendingMonth`, `bestSavingsMonth`,
`monthsAnalysed`, and a per-category month-by-month breakdown (call `/analytics/categories`
once per month, or show the period totals).

**7. `services/leaks.ts`.** `GET /leaks` does not exist. Use `GET /insights/leaks?month=YYYY-MM`
(see "Budgets and spending insights" below): `{month, asOf, algorithmVersion, period, items: [{id, kind, basis, title, description, amount, countsTowardTotal, transactionIds}], actualMonthlyTotal, possibleDuplicateTotal, counts}`.
Map `estimatedMonthlyLoss` ← `amount`; annual loss = `amount` × 12 only where
`countsTowardTotal` is true; there is no `severity`, `suggestion` or `evidence` (use
`description` and `transactionIds`). Show possible duplicates separately; never add them to the loss total.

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

### TypeScript interface (contract v0.4)

v0.4 (`dashboard-1.1`) is v0.3 plus `availability.reasons` and `leaks[].basis`; the three Phase 2
sections now carry real data. **Please review and sign off these changes.**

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
export type LeakBasis = "actual_cost_change" | "actual_cost" | "possible_duplicate_charge";
export interface MoneyLeak {
  id: string; title: string; description: string; kind: LeakKind;
  estimatedMonthlyLoss: Rupees;   // for possible duplicates: the possible extra charge
  basis: LeakBasis;               // v0.4
}

export interface DashboardAvailability {
  healthScore: boolean;   // the score has at least 3 measurable factors
  upcomingBills: boolean; // at least one active tracked recurring payment
  leaks: boolean;         // at least 2 full months of history
  reasons: {              // v0.4: why a flag is false (null when true)
    healthScore: "insufficient_data" | null;
    upcomingBills: "no_tracked_recurring_payments" | null;
    leaks: "insufficient_history" | null;
  };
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
  leaks: MoneyLeak[];                  // [] while unavailable
  leaksMonthlyTotal: Rupees | null;    // actual costs only; null while unavailable
  algorithmVersion: string;            // "dashboard-1.1"
}
```

### Nullable and signed fields

| Field | When it's `null` or unusual | Suggested handling |
|---|---|---|
| `healthScore` | `null` when fewer than 3 factors can be measured | "Add more data" card (details from `GET /health-score`). `health-score-card.tsx:9` reads `health.band`, so it will crash on `null` without a guard. |
| `thisMonth.savingsRate` | `null` when income is 0; negative when overspending | Show "—" for `null` (not `formatPercent(null)` = "0%") |
| `netSurplusThisMonth` | Negative when spending exceeds income | "Spending exceeded income by ₹…" in the loss colour, not green |
| `spendingByCategory[].changeVsLastMonth` | `null` when last month had no spending in that category; can exceed 1 | "New this month" for `null` (not "No change"); show values above 100 % as they are |
| `spendingByCategory[].categoryId` | `null` for "Uncategorised" | Use `categoryId ?? "uncategorised"` as the React key |
| `upcomingBillsTotal`, `leaksMonthlyTotal` | `null` while the feature is unavailable | Don't show a total |

### Availability handling

Check `availability` before deciding what an empty list means:

| `availability.x` | List | Show |
|---|---|---|
| `false` | `[]` | Explain using `availability.reasons`: `no_tracked_recurring_payments` → "Confirm your recurring payments"; `insufficient_history` → "Not enough history yet"; `insufficient_data` → "Add more data" |
| `true` | `[]` | "Nothing to show" (e.g. "No payments due in the next 30 days", "No money leaks found") |
| `true` | non-empty | The list, and the backend's total |

In v0.4 the flags reflect each user's data. Show `leaksMonthlyTotal` as the money leaking each month; possible duplicates (`basis: "possible_duplicate_charge"`) are listed but not in that total.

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

## Profile and accounts (Phase 2 M0)

New endpoints, all requiring `Authorization: Bearer <accessToken>` (sent from the Next server,
as for the dashboard). Full rules, examples and errors:
[API_CONTRACT.md → Accounts](API_CONTRACT.md#accounts) and
[API_CONTRACT.md → Profile](API_CONTRACT.md#profile).

| Method and path | Use | Success |
|---|---|---|
| `GET /api/v1/profile` | Load the profile form (defaults with `exists: false` before the first save) | `200` |
| `PUT /api/v1/profile` | Save the whole profile | `201` first time, `200` after |
| `GET /api/v1/accounts` | List accounts (now with balances) | `200` |
| `POST /api/v1/accounts` | Add an account | `201` |
| `PATCH /api/v1/accounts/{id}` | Edit an account or update its balance | `200` |

There is no `DELETE /accounts/{id}`; to hide an account, send `{"isActive": false}`.

### TypeScript interfaces

```ts
type Money = string; // "84250.00", "-12345.67"
type IsoDate = string; // "2026-12-01"
type AccountType =
  | "savings" | "current" | "credit_card" | "wallet" | "cash" | "loan" | "investment";

interface Account {
  id: string;
  name: string;
  accountType: AccountType;
  institution: string | null;
  last4: string | null;
  isActive: boolean;
  currentBalance: Money | null; // signed; null when no balance entered
  balanceAsOf: IsoDate | null;  // null exactly when currentBalance is null
}

interface AccountCreate {
  name: string;
  accountType: AccountType;
  institution?: string | null;
  last4?: string | null;      // exactly 4 digits, as a string
  isActive?: boolean;         // default true
  currentBalance?: Money | null; // send together with balanceAsOf
  balanceAsOf?: IsoDate | null;
}

type AccountUpdate = Partial<AccountCreate>; // send only the fields that changed

interface Profile {
  exists: boolean;
  monthlyIncome: Money | null;
  incomeType: "salaried" | "self_employed" | "business" | "freelance" | "other" | null;
  dependents: number;                // 0–20
  cityTier: 1 | 2 | 3 | null;
  taxRegime: "old" | "new" | null;
  riskAppetite: "low" | "moderate" | "high" | null;
  emergencyFundTargetMonths: number; // 1–24
  lowBalanceThreshold: Money | null;
  createdAt: string | null;
  updatedAt: string | null;
}

type ProfileUpdate = Omit<Profile, "exists" | "createdAt" | "updatedAt">;
```

### How to integrate

**Profile page**
1. `GET /profile` to fill the form. If `exists` is `false`, show it as a first-time setup with
   the returned defaults (`dependents: 0`, `emergencyFundTargetMonths: 6`).
2. On save, `PUT /profile` with **every** field of `ProfileUpdate` (the form's full state).
   `PUT` replaces the profile: a field left out goes back to its default.
3. Treat `201` and `200` the same (both return the saved profile); `201` only means it was the
   first save.
4. Send `dependents`, `cityTier` and `emergencyFundTargetMonths` as JSON numbers (convert
   `<input>` values with `Number(...)`), and money as strings like `"120000.00"`.
5. Don't send `exists`, `createdAt` or `updatedAt` (unknown keys are rejected).

**Accounts page**
1. `GET /accounts`. Show `currentBalance` with `balanceAsOf` ("₹84,250.00 as of 1 Dec 2026");
   when `currentBalance` is `null`, show "Add balance".
2. Credit cards and loans: a negative balance means money owed. Display `"-12345.67"` as
   "₹12,345.67 due" (or outstanding) rather than as a minus sign.
3. Adding an account: `POST /accounts`. Only offer negative balances for `credit_card` and
   `loan`, and validate `last4` as 4 digits before sending.
4. Updating a balance: `PATCH /accounts/{id}` with both `currentBalance` and `balanceAsOf`
   (default the date to today). Never send just one of them.
5. Editing other fields: `PATCH` only the changed fields; the balance stays as it is.
6. Changing the type of an account with a negative balance to a type that can't be negative
   is rejected (`NEGATIVE_BALANCE_NOT_ALLOWED`). Ask the user to update or clear the balance
   in the same request.
7. `404 ACCOUNT_NOT_FOUND` on `PATCH`: the account no longer exists for this user; reload the
   list.

**Errors to handle**

| Response | Show |
|---|---|
| `422 VALIDATION_ERROR` | Field messages from `details[]`. `field` is `body.<camelCaseName>` for single fields; `"body"` for rules that involve two fields (balance pair, a required field sent as `null`) |
| `422 NEGATIVE_BALANCE_NOT_ALLOWED` | "Only credit cards and loans can have a negative balance" (`details.accountType`, `details.currentBalance`) |
| `404 ACCOUNT_NOT_FOUND` | "This account no longer exists"; reload |
| `401 NOT_AUTHENTICATED` | Clear the cookie and go to `/login` |

**Dates:** `balanceAsOf` can't be later than today **in India time**. Use the user's local date
only if the frontend runs in IST; otherwise compute today's date for `Asia/Kolkata`.

**New category:** `GET /categories` now also returns `bank_charges` ("Fees & Charges",
expense, group "Other", id `2053047c-b3bf-55b7-98c0-cd7c6babcba2`). Add an icon for it if
categories are mapped to icons by slug.

## Recurring payments (Phase 2 M1)

Rules, examples and errors: [API_CONTRACT.md → Recurring payments](API_CONTRACT.md#recurring-payments-phase-2-m1).
The dashboard's `upcomingBills` stays empty until dashboard v0.4 (M6); a recurring page can
use these endpoints directly.

```ts
type RecurringKind = "salary" | "rent" | "emi" | "sip" | "bill" | "subscription" | "insurance" | "other";
type Frequency = "weekly" | "monthly" | "quarterly" | "yearly";

interface RecurringPayment {
  id: string; name: string; kind: RecurringKind;
  txnType: "expense" | "income" | "investment";
  amount: Money; frequency: Frequency;
  dayOfMonth: number | null; startDate: IsoDate; endDate: IsoDate | null;
  merchant: string | null; categoryId: string | null; accountId: string | null;
  isActive: boolean; source: "manual" | "detected";
  nextDueDate: IsoDate | null;
}

interface Alert { severity: "info" | "warning" | "critical"; code: string; message: string;
                  details: Record<string, unknown> | null; }

interface RecurringCandidate {
  matchKey: string; name: string; merchant: string; txnType: RecurringPayment["txnType"];
  suggestedKind: RecurringKind; frequency: "monthly" | "weekly";
  dayOfMonth: number | null; weekday: string | null;
  typicalAmount: Money; latestAmount: Money;
  amountChange: { previousAmount: Money; latestAmount: Money; change: Money;
                  changeRatio: number | null; isSignificant: boolean } | null;
  occurrences: number; firstSeen: IsoDate; lastSeen: IsoDate; nextDueDate: IsoDate | null;
  confidence: number; isSubscription: boolean;
  categoryId: string | null; accountId: string | null;
}

interface Bill {
  id: string; recurringPaymentId: string; name: string; kind: RecurringKind;
  txnType: RecurringPayment["txnType"]; dueDate: IsoDate; amount: Money;
  amountIsEstimate: boolean; status: "paid" | "overdue" | "due_soon" | "scheduled";
  paidTransactionId: string | null;
}
```

Suggested screens:
1. **Detected for you:** `GET /recurring/candidates`. Show name, amount, frequency,
   confidence (e.g. "95% sure") and an "Amount changed" badge when
   `amountChange.isSignificant`. "Track" calls `POST /recurring/candidates/confirm` with
   `{matchKey}` (optionally a new `name`/`kind`). A "Not recurring" (reject) button isn't
   available yet.
2. **Tracked payments:** `GET /recurring`; show `alerts[].message` above the list. Add/edit
   with `POST`/`PATCH`, delete with `DELETE` (204, no body).
3. **Upcoming bills:** `GET /recurring/upcoming?days=30`; group by `status`, show `totalDue`.
   Mark `amountIsEstimate` amounts as "≈".
4. Handle `409 RECURRING_ALREADY_TRACKED` with "Already tracked" (link to
   `details.recurringPaymentId`) and `422 INVALID_SCHEDULE` as a form error.
5. `409 DATA_CONFLICT`: reload the form data and let the user retry.
6. Upcoming bills always include each payment's current due date, so an old unpaid bill stays
   visible as `overdue`. Suggest "Link a transaction" when a payment was made late.

## Forecast and health score (Phase 2 M4 + M5)

Rules and examples: [API_CONTRACT.md → Forecasting](API_CONTRACT.md#forecasting-phase-2-m4) and
[→ Financial health score](API_CONTRACT.md#financial-health-score-phase-2-m5).

```ts
interface Flows { income: Money; expenses: Money; investments: Money }
interface MonthForecast {
  month: YearMonth; income: Money; expenses: Money; investments: Money;
  netSurplus: Money; cashAfterInvestments: Money; recurring: Flows; variable: Flows;
  projectedClosingBalance: Money | null;
}
interface BalanceInfo {
  startingBalance: Money | null;
  accounts: { accountId: string; name: string; enteredBalance: Money; balanceAsOf: IsoDate;
              balanceToday: Money; isStale: boolean }[];
  accountsWithoutBalance: string[]; unassignedTransactionCount: number; staleCount: number;
}
interface ForecastResponse {
  asOf: IsoDate; algorithmVersion: string; horizonMonths: number; historyMonths: YearMonth[];
  forecasts: MonthForecast[];
  confidence: { level: "high" | "medium" | "low";
                checks: { code: "history_months" | "recurring_coverage" | "regular_income"; met: boolean; message: string }[] };
  accuracy: { method: "backtest"; monthsEvaluated: number; expensesWape: number | null;
              reason: "no_actual_expenses" | null;
              perMonth: { month: YearMonth; actual: Money; forecast: Money; absoluteError: Money; percentageError: number | null }[] } | null;
  accuracyUnavailableReason: "insufficient_history" | null;
  balance: BalanceInfo; alerts: Alert[]; disclaimer: string;
}
interface CashflowResponse {
  asOf: IsoDate; algorithmVersion: string; days: number; startingBalance: Money; endingBalance: Money;
  lowBalanceThreshold: Money; thresholdSource: "profile" | "default";
  minimumBalance: Money; minimumBalanceDate: IsoDate; firstLowBalanceDate: IsoDate | null;
  balance: BalanceInfo; daily: { date: IsoDate; inflow: Money; outflow: Money; balance: Money }[];
  alerts: Alert[]; disclaimer: string;
}
type HealthFactorId = "savings_rate" | "emergency_fund" | "emi_burden" | "budget_adherence"
  | "spending_stability" | "investment_consistency";
interface HealthFactor {
  id: HealthFactorId; label: string; weight: number; available: boolean; score: number | null;
  contribution: number | null; value: number | null; valueUnit: "ratio" | "months"; target: string;
  note: string; recommendation: string | null; missingReason: string | null;
}
interface HealthScoreResponse {
  asOf: IsoDate; formulaVersion: string; score: number | null;
  band: "strong" | "steady" | "fragile" | "critical" | null; changeFromLastMonth: number | null;
  factorsAvailable: number; missingFactors: HealthFactorId[]; explanation: string;
  recommendations: string[]; factors: HealthFactor[]; disclaimer: string;
}
```

Suggested screens:
1. **Forecast:** a 3-month table/chart from `forecasts`, labelled "estimate"; show the
   confidence badge with its `checks` messages, and `accuracy.expensesWape` as "past forecasts
   were off by about X%" (or "not enough history yet" when `accuracy` is null). Show
   `disclaimer`.
2. **Cash flow:** line chart of `daily[].balance` with a horizontal line at
   `lowBalanceThreshold`; highlight `firstLowBalanceDate`. On `422 BALANCE_REQUIRED`, prompt
   "Add your current balance" (link to the accounts page, `PATCH /accounts/{id}`). Show
   `balance.accounts[].isStale` as "balance is old".
3. **Health score:** dial with `score`/`band` (or "Add more data" when `score` is null, using
   each factor's `recommendation`); list factors with `note`, `contribution` and `target`;
   `changeFromLastMonth` as ▲/▼ (hide when null). `value` is a ratio except
   `emergency_fund` (`valueUnit: "months"`). Always show `disclaimer`.

## Budgets and spending insights (Phase 2 M2 + M3)

Rules, examples and errors: [API_CONTRACT.md → Budgets](API_CONTRACT.md#budgets-phase-2-m2) and
[→ Spending insights](API_CONTRACT.md#spending-insights-phase-2-m3). All endpoints take an
optional `?month=YYYY-MM` (default: current month).

```ts
type BudgetStatus = "healthy" | "warning" | "exceeded";

interface Budget {
  id: string; categoryId: string; category: string; categoryGroup: string; isEssential: boolean;
  month: YearMonth; limitAmount: Money; spent: Money; remaining: Money; overBy: Money;
  utilization: number; projectedSpend: Money | null; status: BudgetStatus; transactionCount: number;
}
interface BudgetSummary {
  budgetCount: number; totalLimit: Money; totalSpent: Money; totalRemaining: Money; totalOverBy: Money;
  utilization: number | null; status: BudgetStatus | null;
  counts: { healthy: number; warning: number; exceeded: number };
}
interface BudgetList {
  month: YearMonth; asOf: IsoDate; monthPhase: "past" | "current" | "future"; algorithmVersion: string;
  items: Budget[]; summary: BudgetSummary; alerts: Alert[];
}
interface BudgetRecommendation {
  categoryId: string; category: string; isEssential: boolean; monthsOfHistory: number;
  medianMonthlySpend: Money | null; recommendedLimit: Money | null;
  basis: "essential_plus_5_percent" | "discretionary_minus_10_percent" | "insufficient_history";
  currentLimit: Money | null;
}

interface Period { dateFrom: IsoDate; dateTo: IsoDate }
interface CategoryChange {
  categoryId: string | null; category: string; amount: Money; share: number; transactionCount: number;
  previousAmount: Money; change: Money; changeRatio: number | null; isNew: boolean;
}
interface UnusualExpense {
  transactionId: string | null; date: IsoDate; merchant: string | null; categoryId: string;
  category: string; amount: Money; typicalAmount: Money; timesTypical: number | null;
  historyCount: number; score: number | null; rule: "robust_z" | "far_above_regular_spending";
  explanation: string;
}
interface SpendingInsights {
  month: YearMonth; asOf: IsoDate; algorithmVersion: string; isPartialMonth: boolean;
  period: Period; comparedTo: Period; totalSpent: Money; previousTotalSpent: Money;
  change: Money; changeRatio: number | null; categories: CategoryChange[];
  biggestIncreases: CategoryChange[]; biggestDecreases: CategoryChange[];
  unusualExpenses: UnusualExpense[];
  recurring: { activeCount: number; monthlyOutflow: Money; subscriptionCount: number; subscriptionsMonthly: Money };
}
interface Leak {
  id: string; kind: "subscription" | "fees" | "duplicate";
  basis: "actual_cost_change" | "actual_cost" | "possible_duplicate_charge";
  title: string; description: string; amount: Money; countsTowardTotal: boolean; transactionIds: string[];
}
interface LeakList {
  month: YearMonth; asOf: IsoDate; algorithmVersion: string; period: Period; items: Leak[];
  actualMonthlyTotal: Money; possibleDuplicateTotal: Money;
  counts: { subscription: number; fees: number; duplicate: number };
}
interface InsightAlerts { month: YearMonth; asOf: IsoDate; items: Alert[];
                          counts: { critical: number; warning: number; info: number } }
interface InsightSummary {
  month: YearMonth; asOf: IsoDate; isPartialMonth: boolean;
  spending: { totalSpent: Money; previousTotalSpent: Money; changeRatio: number | null; topCategory: string | null };
  budgets: BudgetSummary;
  leaks: { count: number; actualMonthlyTotal: Money; possibleDuplicateTotal: Money };
  unusualExpenseCount: number; alertCounts: { critical: number; warning: number; info: number };
}
```

Suggested screens:
1. **Budgets:** `GET /budgets` for the month picker; progress bar = `utilization` (cap the bar at
   100%, show `overBy` when exceeded). Colour by `status`. Show `alerts[].message` above the list.
   Create with `POST /budgets` (offer expense categories only), edit the limit with `PATCH`,
   delete with `DELETE` (204). "Suggest limits" uses `GET /budgets/recommendations`; when
   `basis` is `insufficient_history`, say "needs 2 months of history".
2. **Spending insights:** `GET /insights/spending`; when `isPartialMonth` is true, label the
   comparison "vs the same days last month". Show each unusual expense's `explanation` as is.
3. **Leaks:** `GET /insights/leaks`. Show `actualMonthlyTotal` as "money leaking each month"
   and `possibleDuplicateTotal` separately as "possible duplicates to check"; never add them.
   Phrase duplicates as "possible", exactly as `title` / `description` do.
4. **Dashboard card:** `GET /insights/summary` gives one snapshot (spending, budget status, leak
   totals, alert counts) until dashboard v0.4 (M6) integrates these figures.
5. Errors: `409 BUDGET_ALREADY_EXISTS` → "A budget for this category and month exists" (link
   to `details.budgetId`); `422 CATEGORY_NOT_EXPENSE`; `422 INVALID_MONTH` from the month picker.

## Remaining integration tasks

1. Connect account creation and editing, profile updates, and transaction CRUD
   using the existing authenticated server client. Select accounts from the
   signed-in user's account list. The backend derives ownership from the token.
2. Integrate analytics, Money Leaks, recurring payments, budgets, and forecast
   using the response shapes above. Preserve null and insufficient-history states.
   Cash-flow projections need a dated opening balance snapshot.
3. For CSV import, require Alembic revision `0004` on the intended development
   database. Forward multipart `FormData` from the Next.js server without setting
   the Content-Type header manually. Show the preview and any duplicate or
   transaction-type decisions before confirming. Fetch import history from the
   server. Follow the exact fields and retry behavior in
   [CSV statement import](API_CONTRACT.md#csv-statement-import).
4. Wire single Stress Test requests with `scenario`, compare requests with
   `scenarios`, and Digital Twin requests to `POST /api/v1/simulations/what-if`.
   Label dated user-entered snapshots, estimated starting cash, baseline
   projections, and simulated values distinctly. See the
   [Stress Test](API_CONTRACT.md#stress-test) and
   [Digital Twin](API_CONTRACT.md#digital-twin) examples.

Batch 3 import verification and Batch 4 read-only snapshot verification passed
on disposable local PostgreSQL 17. Batch 4 adds no migration. Frontend Phase 2
wiring and production database verification remain outside those results.
