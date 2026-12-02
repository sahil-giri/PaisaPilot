# Analytics — API contract (proposal)

Status: **proposed by the frontend, not yet confirmed by the backend.**
The route names below are the frontend's guess: Madhav already has analytics summary, category
spending and monthly trend functionality, but the frontend has not seen his code. The frontend
already works against this contract using mock data (`NEXT_PUBLIC_USE_MOCKS=true`). To go live:
agree the routes and shapes, then set `NEXT_PUBLIC_USE_MOCKS=false`.
TypeScript source of truth: `src/types/analytics.ts` (reuses `CashflowPoint` and `CategorySpend`
from `src/types/finance.ts`). Reference implementation: `buildAnalytics()` in `src/mocks/analytics.ts`.
If his routes or fields differ, only `src/services/analytics.ts` (the `PATHS` constant and the
`Promise.all`) needs to change, as long as the shapes below hold.

## Conventions (same as dashboard, transactions and leaks)

- Base URL: `{NEXT_PUBLIC_API_BASE_URL}` (default `http://localhost:8000/api/v1`).
- JSON bodies and query parameters are camelCase.
- Money is a JSON number in **rupees**, never paise. Amounts are **positive**, except `netSavings` and `savingsRate`, which are negative when more was spent than earned.
- Dates are `"YYYY-MM-DD"`, months are `"YYYY-MM"`, no timezone.
- Errors: non-2xx with `{ "detail": ... }`. The frontend shows one generic error screen if any of the three requests fails.
- Auth: none yet (a header added in `src/lib/api/client.ts`; no contract change).

## Shared query parameter

| Param    | Type       | Default | Behaviour |
| -------- | ---------- | ------- | --------- |
| `months` | integer 1–12 | `6`   | Calendar months ending with the month of "today" (the current month is included). The frontend always sends `6` |

All three endpoints must describe the **same window**. Months before the user's first transaction are
left out, so fewer than `months` entries can come back. Months inside the window with no transactions
stay in as zeros (no gaps). No transactions at all means an empty window.

---

## GET /analytics/summary

```json
{
  "asOf": "2026-12-28",
  "periodStart": "2026-07-01",
  "monthsAnalysed": 6,
  "totalIncome": 728000,
  "totalExpenses": 554000,
  "netSavings": 174000,
  "savingsRate": 0.239,
  "averageMonthlyIncome": 121333,
  "averageMonthlyExpenses": 92333,
  "highestSpendingMonth": { "month": "2026-10", "expenses": 101500 },
  "bestSavingsMonth": { "month": "2026-11", "savingsRate": 0.296 }
}
```

| Field | Type | Notes |
| ----- | ---- | ----- |
| `asOf` | date | Date the analysis was calculated for |
| `periodStart` | date | First day of the first month analysed |
| `monthsAnalysed` | integer ≥ 0 | `0` = no transactions yet. The UI shows a "nothing to analyse yet" state; send zero totals and `null` highlights |
| `totalIncome`, `totalExpenses` | number | Sums over the window. Must equal the sum of `GET /analytics/monthly-trends` |
| `netSavings` | number | `totalIncome - totalExpenses`, may be negative |
| `savingsRate` | number | `netSavings / totalIncome` as a ratio (0.24 = 24%), negative when overspending, **`0` when `totalIncome` is 0** (the UI then shows "no income recorded") |
| `averageMonthlyIncome`, `averageMonthlyExpenses` | number | Total ÷ `monthsAnalysed`, whole rupees |
| `highestSpendingMonth` | `{month, expenses}` or `null` | `null` when there are no expenses |
| `bestSavingsMonth` | `{month, savingsRate}` or `null` | `null` when no month has income |

## GET /analytics/monthly-trends

Bare array, oldest → newest, ending with the current month, **no gaps**.
It is the dashboard's `CashflowPoint` plus two fields, so it can feed the same chart.

```json
[
  { "month": "2026-07", "income": 118000, "expenses": 87000, "netSavings": 31000, "savingsRate": 0.263 }
]
```

| Field | Type | Notes |
| ----- | ---- | ----- |
| `month` | `YYYY-MM` | |
| `income`, `expenses` | number | Whole-month totals; `0` for a month with no transactions |
| `netSavings` | number | `income - expenses`, may be negative |
| `savingsRate` | number | `netSavings / income`; negative when overspending; `0` when `income` is 0 |

## GET /analytics/categories

Bare array of **expense** categories that have spending in the window, **biggest `periodTotal` first**
(ties by `categoryId`). Categories with no spending in the whole window are omitted.
It is the dashboard's `CategorySpend` plus period fields.

```json
[
  {
    "categoryId": "food-dining",
    "category": "Food & dining",
    "amount": 12500,
    "share": 0.136,
    "changeVsLastMonth": 0.179,
    "periodTotal": 70900,
    "periodShare": 0.128,
    "monthlyAverage": 11817,
    "monthly": [
      { "month": "2026-07", "amount": 10200 },
      { "month": "2026-08", "amount": 12800 }
    ]
  }
]
```

| Field | Type | Notes |
| ----- | ---- | ----- |
| `categoryId`, `category` | string | `categoryId` is the stable slug from `GET /categories`; `category` is the label |
| `amount`, `share`, `changeVsLastMonth` | number | **Exactly the dashboard meaning, about the LATEST month**: spent that month, share of that month's spending (0–1), change versus the month before as a ratio (`0` if there was no spend the month before) |
| `periodTotal` | number | Spent in this category over the whole window |
| `periodShare` | number | Share of ALL spending in the window, 0–1. Shares add up to 1 |
| `monthlyAverage` | number | `periodTotal ÷ monthsAnalysed`, whole rupees |
| `monthly` | `{month, amount}[]` | One entry for **every** month of the window, oldest → newest, `0` where nothing was spent |

## Consistency rules the UI relies on (it does not recompute any of them)

- `summary.totalIncome` / `totalExpenses` = sum of the monthly points.
- `sum(categories[].periodTotal)` = `summary.totalExpenses`, and each month's category amounts add up to that month's `expenses`.
- The dashboard's `spendingByCategory` equals the latest-month fields of this response; the dashboard's `cashflow` equals the monthly points.
- Everything is calculated from the same transactions `GET /transactions` returns.

## Open questions for Madhav

1. **Routes and shapes:** what are your existing routes and response shapes for summary, category breakdown and monthly trends? Do you prefer three endpoints (above) or one aggregate `GET /analytics` returning `{ summary, monthly, categories }`? The shapes work either way.
2. **Current month:** is the in-progress month included? The frontend assumes yes. Averages then include a partly finished month, and a brand new month with no data yet counts as a zero month. Should averages cover only completed months?
3. **Window:** are all three endpoints guaranteed to use the same window, with zero-filled months and months before the first transaction dropped?
4. **`savingsRate`:** is it a ratio that can be negative, with `0` when income is 0? (Any different convention, such as a percentage 0–100, would change the UI.)
5. **Categories:** are `categoryId`s the same slugs as `GET /categories`? Are income categories excluded from the breakdown?
6. **Precision:** whole rupees or paise/decimals? Rounding of averages?
7. **Highlights:** are `highestSpendingMonth` and `bestSavingsMonth` easy to add? If not, the frontend can drop that card.
8. **Limits:** is `months` up to 12 fine? (Charts are tuned for about 6 months; 12 works but is tighter on a phone.)
