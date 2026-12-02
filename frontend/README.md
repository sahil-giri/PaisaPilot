# PaisaPilot — Frontend

Next.js (App Router) + TypeScript + Tailwind CSS v4. Talks to the FastAPI backend
through a typed service layer; runs fully on mock data until the API exists.

## Run it

```bash
cd frontend
npm install
cp .env.example .env.local   # optional: defaults already use mock data
npm run dev                  # http://localhost:3000  (redirects to /dashboard)
```

| Command | Purpose |
| --- | --- |
| `npm run dev` | Dev server |
| `npm run build` | Production build (also typechecks) |
| `npm start` | Serve the production build |
| `npm run lint` | ESLint |

Requires Node 20.9+ (developed on Node 22).

## Environment

| Variable | Default | Meaning |
| --- | --- | --- |
| `NEXT_PUBLIC_USE_MOCKS` | `true` | `false` = call the real FastAPI backend |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | FastAPI base URL incl. version prefix |

`NEXT_PUBLIC_*` values are shipped to the browser. **Never put secrets in them.**
These are read at build time, so restart `dev` / rebuild after changing them.

## Structure

```
src/
├── app/                    Routes only (thin). (app)/ = pages inside the sidebar shell
├── components/
│   ├── ui/                 Design system: Button, Card, Badge, Input, Typography, Amount, Skeleton, Empty/ErrorState
│   └── layout/             AppShell, Sidebar, MobileNav, PageHeader, FeaturePlaceholder
├── features/<feature>/     Feature-specific components + logic (dashboard, transactions, leaks, analytics)
├── services/               The ONLY layer UI code calls for data (mock <-> http switch lives here)
├── mocks/                  Typed mock payloads
├── types/                  API contract (what the UI expects from FastAPI): finance.ts, transactions.ts, leaks.ts, analytics.ts
├── config/navigation.ts    Single source of truth for nav, page titles, placeholder copy
└── lib/                    api client, config, formatting (₹ / lakh grouping), cn()
```

## Connecting the real backend

1. Match the JSON in `src/types/finance.ts` (camelCase) on the FastAPI side, or change the type here first.
2. Set `NEXT_PUBLIC_USE_MOCKS=false` and `NEXT_PUBLIC_API_BASE_URL`.
3. Endpoints the frontend expects:
   - `GET /dashboard/overview` → `DashboardOverview`
   - `GET /categories` → `Category[]`
   - `GET /transactions?q&categoryId&type&dateFrom&dateTo&page&pageSize` → `TransactionList`
     (full spec: [`docs/transactions-api-contract.md`](docs/transactions-api-contract.md))
   - `GET /leaks` → `LeakReport` (full spec: [`docs/leaks-api-contract.md`](docs/leaks-api-contract.md))
   - `GET /analytics/summary`, `GET /analytics/monthly-trends`, `GET /analytics/categories` (`?months=6`) → combined into one `AnalyticsReport`
     (proposed routes, full spec: [`docs/analytics-api-contract.md`](docs/analytics-api-contract.md))
4. FastAPI must allow the frontend origin via CORS if the browser calls it directly.

## URL-driven state

Filters live in the URL, not in component state (see `features/transactions/filters.ts`):
`/transactions?q=swiggy&type=expense&categoryId=food-dining&dateFrom=2026-11-01&page=2`.
The page is a Server Component that awaits `searchParams` inside `<Suspense>`; the filter
bar is a plain GET `<Form>` (`next/form`), so links are shareable and refresh safe. URL
values are validated/sanitised before they reach a service.

## Sample data

Mock money is generated in one place, `src/mocks/transactions.ts`; the dashboard mock is
**derived** from it, so the two screens always agree to the rupee. The Money Leaks mock
(`src/mocks/leaks.ts`) *detects* leaks from those same transactions, and the dashboard's leak card shows its top 3.
The Analytics mock (`src/mocks/analytics.ts`) derives its totals, monthly trends and category breakdown from the same transactions too.

## Adding a feature (e.g. Forecast)

1. Add contract types to `src/types/`, a mock to `src/mocks/`, a service to `src/services/`.
2. Build components in `src/features/forecast/components/`.
3. Replace `<FeaturePlaceholder href="/forecast" />` in `src/app/(app)/forecast/page.tsx`
   with a page that wraps an async component in `<Suspense>`.

## Next.js 16 notes

`cacheComponents` is enabled: data fetching must sit inside `<Suspense>`, and
`error.tsx` receives `retry` (not `reset`). See `AGENTS.md` and
`node_modules/next/dist/docs/` before changing routing/caching behaviour.
