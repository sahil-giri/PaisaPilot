# Transactions & Categories — API contract (proposal)

Status: **proposed by the frontend, not yet implemented by the backend.**
The frontend already works against this contract using mock data
(`NEXT_PUBLIC_USE_MOCKS=true`). To go live: implement the endpoints below, then set
`NEXT_PUBLIC_USE_MOCKS=false`. TypeScript source of truth: `src/types/transactions.ts`.
If the backend needs something different, tell the frontend (or change that file first)
so the compiler points at every affected component.

## Conventions (same as the dashboard endpoint)

- Base URL: `{NEXT_PUBLIC_API_BASE_URL}` (default `http://localhost:8000/api/v1`).
- JSON bodies **and query parameters are camelCase**. (FastAPI: use `alias=` / a camelCase alias generator.)
- Money is a JSON number in **rupees**, never paise. All amounts are **positive**; direction comes from `type`.
- Dates are calendar dates `"YYYY-MM-DD"` with no timezone.
- Errors: non-2xx with FastAPI's usual `{ "detail": ... }`. The frontend shows a generic error screen, so exact messages are not user-facing.
- Auth: none yet. (When added it will be a header applied in `src/lib/api/client.ts`; no contract change.)

---

## GET /categories

Returns every category, in display order (spending categories first, then income). Not paginated.
Category `id`s are **stable slugs** (lowercase letters, digits, hyphens; max 50 chars) and must
never change once issued. `label` is display text and may change freely.

```json
[
  { "id": "rent",        "label": "Rent",          "type": "expense" },
  { "id": "food-dining", "label": "Food & dining", "type": "expense" },
  { "id": "salary",      "label": "Salary",        "type": "income"  }
]
```

| Field   | Type                    | Notes                                  |
| ------- | ----------------------- | -------------------------------------- |
| `id`    | string                  | Stable slug. Reference this, not label |
| `label` | string                  | Display text                           |
| `type`  | `"income" \| "expense"` | Which transactions may use it          |

---

## GET /transactions

### Query parameters (all optional)

| Param        | Type                    | Default | Behaviour |
| ------------ | ----------------------- | ------- | --------- |
| `q`          | string (≤100 chars)     | —       | Case-insensitive **substring** match on `description`. Trim whitespace; empty = no filter |
| `categoryId` | string                  | —       | Exact match on `Category.id`. An unknown id returns an empty list (200), not 404 |
| `type`       | `income` \| `expense`   | —       | Exact match |
| `dateFrom`   | `YYYY-MM-DD`            | —       | **Inclusive** lower bound on `date` |
| `dateTo`     | `YYYY-MM-DD`            | —       | **Inclusive** upper bound on `date` |
| `page`       | integer ≥ 1             | `1`     | 1-based |
| `pageSize`   | integer 1–100           | `20`    | The frontend always sends `20` |

Filters combine with AND. Invalid values (non-numeric `page`, bad date, `type` not in the enum,
`pageSize` > 100) → `422` (FastAPI default validation). The frontend sanitises URL input before
calling, so it never sends these, and it swaps `dateFrom`/`dateTo` if they are reversed.

### Ordering

Always **newest first**: `date` descending, then `id` descending (so paging is stable).
There is no `sort` parameter yet; adding one later is backwards compatible.

### Response `200`

```json
{
  "items": [
    {
      "id": "txn_202612_food-dining_8",
      "date": "2026-12-27",
      "description": "Swiggy",
      "amount": 1425,
      "type": "expense",
      "categoryId": "food-dining",
      "paymentMethod": "upi"
    }
  ],
  "page": 1,
  "pageSize": 20,
  "totalItems": 204,
  "totalPages": 11,
  "summary": { "totalIncome": 728000, "totalExpenses": 554000 }
}
```

| Field                 | Notes |
| --------------------- | ----- |
| `items`               | The requested page (≤ `pageSize`). |
| `page`, `pageSize`    | Echo the values actually used. |
| `totalItems`          | Count of ALL transactions matching the filters, across pages. |
| `totalPages`          | `ceil(totalItems / pageSize)`; `0` when nothing matches. |
| `summary`             | Sums over **all** matching transactions (not just this page). `totalIncome` = sum of `type=income`, `totalExpenses` = sum of `type=expense`. Both `0` when nothing matches. |

A `page` beyond `totalPages` is **not an error**: return `200` with `items: []` and the correct
`totalItems` / `totalPages`. The UI shows a "that page is past the end" message with a link to the last page.

### Transaction object

| Field           | Type                                                              | Required | Notes |
| --------------- | ----------------------------------------------------------------- | -------- | ----- |
| `id`            | string                                                            | yes      | Stable, unique. Opaque to the UI |
| `date`          | `YYYY-MM-DD`                                                      | yes      | Day the transaction happened |
| `description`   | string                                                            | yes      | Merchant / payee as it should read on screen |
| `amount`        | number                                                            | yes      | Positive rupees |
| `type`          | `"income" \| "expense"`                                           | yes      | |
| `categoryId`    | string                                                            | yes      | Must exist in `GET /categories` |
| `paymentMethod` | `"upi" \| "card" \| "net_banking" \| "auto_debit" \| "cash" \| "other"` | no | Omit when unknown |

**Extensibility:** the frontend ignores unknown extra fields, so the backend may add fields
(account, notes, tags, `isRecurring`, …) without breaking the UI. Removing or renaming a field is a
breaking change.

### Pydantic sketch

```python
class Category(CamelModel):
    id: str
    label: str
    type: Literal["income", "expense"]

class Transaction(CamelModel):
    id: str
    date: date
    description: str
    amount: float          # rupees; see open question 1
    type: Literal["income", "expense"]
    category_id: str
    payment_method: Literal["upi","card","net_banking","auto_debit","cash","other"] | None = None

class TransactionSummary(CamelModel):
    total_income: float
    total_expenses: float

class TransactionList(CamelModel):
    items: list[Transaction]
    page: int
    page_size: int
    total_items: int
    total_pages: int
    summary: TransactionSummary
```

---

## Related change to the existing dashboard contract

`GET /dashboard/overview` → `spendingByCategory[]` now also carries **`categoryId`** (same slug as
`Category.id`); `category` stays as the display label. Without it the dashboard could not link to
the Transactions filter by category later.

## Consistency expectations

The dashboard and Transactions should agree because they read the same data: for a given month,
`thisMonth.expenses` = sum of that month's `expense` transactions and
`spendingByCategory[].amount` = those transactions grouped by `categoryId`
(the mock data is built exactly this way).

## Open questions for the backend

1. **Precision:** whole rupees as JSON numbers (what the mock uses), or paise/decimals? If decimals,
   `amount` stays a number but the frontend's `formatINR` (currently 0 fraction digits) needs a decision.
2. **Category ownership:** fixed system list, or user-editable? (Only affects who may add ids; the contract is the same.)
3. **Multi-select categories** (`categoryId=a&categoryId=b`) and a `sort` parameter are not in v1. Say if you want them.
4. **CORS:** not needed today (the Next.js server calls the API, not the browser). Needed only if a client component starts calling it.
