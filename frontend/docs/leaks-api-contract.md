# Money Leaks — API contract (proposal)

Status: **proposed by the frontend, not yet implemented by the backend.**
The frontend already works against this contract using mock data
(`NEXT_PUBLIC_USE_MOCKS=true`). To go live: implement the endpoint below, then set
`NEXT_PUBLIC_USE_MOCKS=false`. TypeScript source of truth: `src/types/leaks.ts`
(and `LeakKind` / `MoneyLeak` in `src/types/finance.ts`).
Reference implementation of the detection rules: `detectLeaks()` in `src/mocks/leaks.ts`.

## Conventions (same as the dashboard and transactions endpoints)

- Base URL: `{NEXT_PUBLIC_API_BASE_URL}` (default `http://localhost:8000/api/v1`).
- JSON bodies are camelCase. (FastAPI: use `alias=` / a camelCase alias generator.)
- Money is a JSON number in **rupees**, never paise. All amounts are **positive**.
- Dates are calendar dates `"YYYY-MM-DD"` with no timezone.
- Errors: non-2xx with FastAPI's usual `{ "detail": ... }`. The frontend shows a generic error screen.
- Auth: none yet (will be a header applied in `src/lib/api/client.ts`; no contract change).

---

## GET /leaks

No query parameters in v1. Analyses the user's transactions over a recent window (the mock uses
every month it has, 6 in the sample; the backend should pick a sensible window, 6 months suggested)
and returns every leak it detected, biggest first.

### Response `200`

```json
{
  "asOf": "2026-12-28",
  "periodStart": "2026-07-01",
  "monthsAnalysed": 6,
  "totalMonthlyLoss": 5052,
  "totalAnnualLoss": 60624,
  "leaks": [
    {
      "id": "delivery-habit",
      "title": "Frequent food-delivery orders",
      "description": "You ordered from Swiggy and Zomato 5 times in Dec (₹8,062) and spend about ₹7,509 a month on delivery.",
      "kind": "habit",
      "estimatedMonthlyLoss": 1502,
      "estimatedAnnualLoss": 18024,
      "severity": "high",
      "categoryId": "food-dining",
      "basis": "Assumes delivery, packaging and platform fees add about 20% to ... It is an estimate, not a total of fees paid.",
      "suggestion": "Cook or pick up a couple of these orders each month, or use a delivery membership ...",
      "occurrences": 30,
      "evidence": [
        { "transactionId": "txn_202612_food-dining_8", "date": "2026-12-26", "description": "Swiggy", "amount": 1714 }
      ]
    }
  ]
}
```

| Field              | Type         | Notes |
| ------------------ | ------------ | ----- |
| `asOf`             | `YYYY-MM-DD` | Date the analysis was calculated for |
| `periodStart`      | `YYYY-MM-DD` | First day of the first month analysed |
| `monthsAnalysed`   | integer ≥ 0  | `0` = no transactions yet. The UI then shows a "nothing to analyse yet" state, so send `leaks: []` with zero totals |
| `totalMonthlyLoss` | number       | Sum of every leak's `estimatedMonthlyLoss` |
| `totalAnnualLoss`  | number       | Exactly `totalMonthlyLoss * 12` |
| `leaks`            | `LeakDetail[]` | Sorted by `estimatedMonthlyLoss` descending, ties by `id`. `[]` when the user is clean (200, not 404) |

### Leak object

| Field                  | Type                                                                                | Required | Notes |
| ---------------------- | ----------------------------------------------------------------------------------- | -------- | ----- |
| `id`                   | string                                                                              | yes      | Stable per rule + subject (e.g. `spike-shopping`), so a later "dismiss" can refer to it |
| `title`                | string                                                                              | yes      | One line, plain language |
| `description`          | string                                                                              | yes      | What was found, with the user's own numbers |
| `kind`                 | `"subscription" \| "fees" \| "interest" \| "duplicate" \| "habit" \| "spike" \| "other"` | yes | Drives the icon and label. Unknown values render as `other` |
| `estimatedMonthlyLoss` | number                                                                              | yes      | Whole rupees, positive |
| `estimatedAnnualLoss`  | number                                                                              | yes      | `estimatedMonthlyLoss * 12` |
| `severity`             | `"high" \| "medium" \| "low"`                                                       | yes      | Suggested: high ≥ ₹15,000/yr, medium ≥ ₹6,000/yr, else low |
| `categoryId`           | string                                                                              | no       | Only when all evidence is in one category (must exist in `GET /categories`). Enables the "See these in Transactions" link |
| `basis`                | string                                                                              | yes      | 1–2 sentences: how the estimate was worked out and what it assumes. Shown under "How we worked this out". Be honest that it is an estimate |
| `suggestion`           | string                                                                              | yes      | One sentence of advice |
| `occurrences`          | integer                                                                             | yes      | Total transactions behind the leak |
| `evidence`             | `{ transactionId, date, description, amount }[]`                                    | yes      | Up to 10, newest first. May be `[]` for leaks with no single transaction (e.g. interest from a statement) |

**Extensibility:** the frontend ignores unknown extra fields. Removing or renaming a field is breaking.

### Detection rules the mock implements (the backend may refine them, but keep the meanings)

| Rule (`id`)            | `kind`         | Fires when | Estimated monthly loss |
| ---------------------- | -------------- | ---------- | ---------------------- |
| `subscription-overlap` | `subscription` | ≥ 2 video-streaming services charged in the latest month they appear | The cheapest of them |
| `delivery-habit`       | `habit`        | Swiggy / Zomato-type orders average ≥ 4 a month | Average monthly delivery spend × 20 % (assumed fees and mark-up) |
| `spike-<categoryId>`   | `spike`        | An expense category has months > 125 % of its median month **and** ≥ ₹1,000 over it (needs ≥ 4 months of history) | Sum of those overshoots ÷ months analysed |
| `duplicate-charges`    | `duplicate`    | Same merchant + same amount (≥ ₹200) charged on the same or consecutive days | Sum of the repeat charges ÷ months analysed |

`interest` (e.g. credit-card interest on a revolving balance) and `fees` (ATM / SMS / annual fees)
cannot be derived from the transaction list alone; they need card or bank statement data. They are in
the contract so the backend can add them without a frontend change. The mock never produces them.

### Pydantic sketch

```python
class LeakEvidence(CamelModel):
    transaction_id: str
    date: date
    description: str
    amount: float

class LeakDetail(CamelModel):
    id: str
    title: str
    description: str
    kind: Literal["subscription", "fees", "interest", "duplicate", "habit", "spike", "other"]
    estimated_monthly_loss: float
    estimated_annual_loss: float
    severity: Literal["high", "medium", "low"]
    category_id: str | None = None
    basis: str
    suggestion: str
    occurrences: int
    evidence: list[LeakEvidence]

class LeakReport(CamelModel):
    as_of: date
    period_start: date
    months_analysed: int
    total_monthly_loss: float
    total_annual_loss: float
    leaks: list[LeakDetail]
```

---

## Related: dashboard contract

`GET /dashboard/overview` → `leaks[]` keeps its existing `MoneyLeak` shape
(`id`, `title`, `description`, `kind`, `estimatedMonthlyLoss`). It should be the **top 3** entries of
`GET /leaks` (same ids and amounts). Extra `LeakDetail` fields are ignored there. The only
contract change is that `kind` may now also be `"habit"` or `"spike"`.

## Consistency expectations

- Leaks are computed from the same transactions `GET /transactions` returns; every `evidence[].transactionId` must exist there.
- `totalMonthlyLoss` = sum of the leaks, `totalAnnualLoss` = × 12, `estimatedAnnualLoss` = × 12 (the UI does not recompute them).

## Open questions for the backend

1. **Window and thresholds:** is 6 months right, and may the thresholds above be tuned per user? (The UI does not care.)
2. **Interest / fees:** will card/bank statement data be available? If so, which `id`s should those leaks use?
3. **Dismissing a leak** ("I use this", "ignore"): not in v1 (the page is read-only). Would need `POST /leaks/{id}/dismiss`, and a stable `id` as above.
4. **Precision:** same open question as transactions: whole rupees or paise/decimals?
5. **Parameters:** an optional `months` query param (1–12) could be added later without breaking anything.
