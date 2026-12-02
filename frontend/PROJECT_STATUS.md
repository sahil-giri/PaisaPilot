# PaisaPilot — Project Status (frontend handoff)

Last updated: 2026-12-02 (layout/overflow fixes after Analytics) · Repo: github.com/sahil-giri/CAPSTONE (`frontend/`) · Backend (FastAPI, Madhav) is developed separately.
Read `README.md` and `AGENTS.md` first. This is an existing project: build on it, don't rebuild.

## Stack
Next.js 16.4.6 (App Router, `cacheComponents` + `partialPrefetching` ON), React 19.3, TypeScript strict, Tailwind v4 (Turbopack loader), lucide-react. No chart/UI/state libraries. Charts are hand-built CSS/SVG with a hidden data table for screen readers.

## Status by feature
| Route | State |
| --- | --- |
| `/dashboard` | Done (mock data) |
| `/transactions` | **Done, read-only** (mock data; backend contract proposed) |
| `/leaks` | **Done, read-only** (mock data, detected from the transactions; backend contract proposed) |
| `/analytics` | **Done, read-only** (mock data, derived from the transactions; backend contract proposed) |
| `/forecast` `/calendar` `/stress-test` `/digital-twin` `/copilot` | Placeholder (`FeaturePlaceholder`, copy in `config/navigation.ts` `preview`) |

## Architecture (conventions to keep)
- `app/` thin routes; `(app)/` = sidebar shell (auth hook point: `(app)/layout.tsx`).
- Data path: `types/*.ts` (API contract) → `mocks/` → `services/<x>.ts` (interface + mock + http, chosen by `config.useMocks`) → async server component inside `<Suspense>`. UI never calls `fetch`/mocks directly.
- `lib/api/client.ts` `apiFetch` (GET, no-store, 10 s timeout, `ApiError`); `lib/api/query.ts` `withQuery` builds query strings.
- Shared UI in `components/ui` (Amount, Badge, Button/`buttonStyles`, Card family, Input, **Select**, **Pagination**, Skeleton, Empty/ErrorState, Heading/Text). Money: always `<Amount>`/`formatINR` (₹, lakh grouping). Dates are `YYYY-MM-DD` strings formatted in UTC (`lib/format.ts`).
- Money Leaks: `types/leaks.ts` → `mocks/leaks.ts` → `services/leaks.ts` → `features/leaks/` (`LeaksContent`, `LeaksSummary`, `LeakCard`, `LeaksSkeleton`, `kinds.ts` for icons/labels) → `app/(app)/leaks/{page,error}.tsx`. The "how we worked this out" section is a native `<details>` (no client JS).
- Analytics: `types/analytics.ts` → `mocks/analytics.ts` (`buildAnalytics()`, pure function over transactions, also the reference for the backend) → `services/analytics.ts` (mock, or THREE parallel http calls composed into one `AnalyticsReport`; routes in the `PATHS` constant) → `features/analytics/` (`AnalyticsContent`, `AnalyticsSummary`, `SavingsRateChart`, `CategoryBreakdown`, `CategoryMonthTable`, `AnalyticsHighlights`, `AnalyticsSkeleton`, `helpers.ts`) → `app/(app)/analytics/{page,error}.tsx`. It reuses the dashboard's `CashflowChart` and `Change` as-is; `MonthlyTrendPoint extends CashflowPoint`, `CategoryTrend extends CategorySpend` (inherited fields keep their dashboard meaning: latest month). The UI never recalculates money. `savingsRate()` and `toCategorySpend()` in `mocks/analytics.ts` are the single definitions of those formulas and the dashboard mock uses them too.
- Feature code in `features/<feature>/` (`components/`, helpers). Tokens/colours in `app/globals.css`.
- Filter/pagination state lives in the **URL**: page reads `searchParams` (a Promise) *inside* Suspense; filters are a GET `next/form`; `features/transactions/filters.ts` sanitises URL input.

## API contracts (frontend expectations; camelCase JSON, rupees, query params camelCase)
- `GET /dashboard/overview` → `DashboardOverview` (`spendingByCategory[]` now has `categoryId` + `category` label).
- `GET /categories` → `Category[]` (stable slug `id`).
- `GET /transactions?q&categoryId&type&dateFrom&dateTo&page&pageSize` → `TransactionList` (items, page, pageSize, totalItems, totalPages, summary{totalIncome,totalExpenses}). Newest first; page past the end = 200 with empty items.
- Full spec + Pydantic sketch + open questions: `docs/transactions-api-contract.md`. **Not yet implemented/confirmed by the backend.**
- `GET /leaks` → `LeakReport` (totals, `leaks[]` with severity, basis, suggestion, evidence transactions). Spec, detection rules, Pydantic sketch, open questions: `docs/leaks-api-contract.md`. **Not yet implemented/confirmed by the backend.** `GET /dashboard/overview` `leaks[]` should be the top 3 of it; `LeakKind` gained `habit` and `spike`.

- `GET /analytics/summary`, `GET /analytics/monthly-trends`, `GET /analytics/categories` (all `?months=6`) → `AnalyticsSummary`, `MonthlyTrendPoint[]`, `CategoryTrend[]`. Spec and open questions: `docs/analytics-api-contract.md`. **Route names are the frontend's guess; Madhav has analytics summary / category / monthly-trend functionality but the frontend has not seen it. Not yet confirmed.**

## Mock data
`mocks/transactions.ts` is the single source of sample money (204 transactions, Jul–Dec 2026, deterministic/seeded, generated from exact per-category monthly totals). `mocks/dashboard.ts` is **derived** from it (cashflow, this month, category spend + change vs last month), so dashboard and Transactions always agree. Sample "today" is `asOf: 2026-12-28`; December bills already paid (rent, EMI, electricity) reappear as January upcoming bills. Sidebar shows a "Sample data" badge while mocks are on.

**Leaks mock:** `mocks/leaks.ts` `detectLeaks()` runs over the mock transactions and finds 4 leaks (≈ ₹5,052/mo, ₹60,624/yr): delivery habit, overlapping streaming subscriptions, and Shopping / Other spending spikes. The dashboard mock's `leaks` are now the top 3 of that report (the old hard-coded card-interest and bank-fee leaks were removed: no transaction data supports them). `MOCK_AS_OF` (in `mocks/transactions.ts`) is the shared sample "today".

**Analytics mock:** `mocks/analytics.ts` `buildAnalytics(transactions, categories, asOf, months)` over the same transactions: 6 months, income ₹7,28,000, spent ₹5,54,000, saved ₹1,74,000 (23.9 %). Highest-spend month Oct (₹1,01,500), best saving month Nov (29.6 %). The latest-month category fields equal the dashboard's `spendingByCategory` exactly, and the dashboard cashflow equals the monthly points. Window = last `months` calendar months to `asOf`'s month, minus months before the first transaction; empty months inside it are zeros.

## Verified vs not verified
Analytics session: strict `tsc` clean on `types/`, `mocks/`, `services/`, `features/`, `components/` and the analytics route using a loose React/lucide type shim (not real `@types/react`; the only error is a shim gap in the untouched `mobile-nav.tsx`); 46 numeric checks on `buildAnalytics` (tie-outs to raw transactions and to the dashboard; empty, one-month, gap, overspent, no-income, no-expense and year-boundary cases); dashboard mock output byte-identical before and after the refactor; 40 assertions on server-rendered HTML of `AnalyticsContent` (full, month-complete, empty, one month, no income, no expenses, overspent), the skeleton and `error.tsx`; every Tailwind class in the analytics files compiles against Tailwind 4.3.3 with the project's `globals.css`. Icons used are only ones already used elsewhere (`Inbox`, `ArrowUpRight`, `ArrowDownRight`, `TriangleAlert`).
Verified in a scratch harness (Money Leaks session: strict `tsc` on `types/`, `mocks/`, `services/`, `features/leaks/kinds.ts`; detector output for the mock, an empty dataset and a synthetic duplicate; server-rendered HTML of `LeaksContent` (full / clean / no-data / service-error) and `DashboardContent` using stubbed `next/link` and `lucide-react`; earlier sessions: (no `node_modules`/network in that session): mock totals tie to the rupee, URL parsing/query/pagination logic, strict `tsc` on the non-JSX modules, and server-rendered HTML of the Transactions and Dashboard content for many URL cases.)
Layout-fix session (2026-12-02, no `node_modules`/network): three overflow fixes applied (see "Layout fixes" below). Verified in a scratch harness: real `AppShell` + `DashboardContent`/`AnalyticsContent`/skeletons rendered to HTML with `react-dom/server` (stubbed `next/link`, `next/form`, `next/navigation`, `lucide-react`), the project's `globals.css` compiled with Tailwind 4.3.3, measured in headless Chromium at 320/360/390/768/1024/1280 px, original vs fixed. Page-level horizontal overflow before: Dashboard 320/360 px, Analytics 320/360/1024 px; after: none at any width. Strict `tsc` with a loose type shim: identical 16 environment errors before and after (missing real `@types/react`, `@types/node`, lucide and fontsource types), none in the five changed files. Web fonts were NOT loaded (system fallback font), so label widths are approximate.
**Not verified:** `npm install`, `next build`, `next lint`, JSX type-checking, real browser behaviour (`next/form`, `error.tsx` `retry`, `cacheComponents` + `searchParams`), lucide icon names used by Leaks (`Clock`, `Copy`, `Percent`, `Receipt`, `Repeat`, `TrendingUp`, `ChevronDown`, `Lightbulb`, `ShieldCheck`) against the installed lucide version, Tailwind classes (`group-open:`) and the mobile layout visually. Run `npm run build && npm run lint` first in the next session and fix anything it reports (this now includes the Analytics files).

## Layout fixes (2026-12-02)
1. Dashboard: `grid-cols-1` added to the grids in `dashboard-content.tsx` and `dashboard-skeleton.tsx` (an implicit single column let wide content, e.g. the Copilot buttons, stretch the page below `lg`). The Copilot suggestion links in `copilot-prompt.tsx` now wrap (`h-auto min-h-8 whitespace-normal py-1.5 text-left` via `buttonStyles` `className`; `cn`/tailwind-merge overrides the button base's `whitespace-nowrap` and `h-8`). The shared `buttonStyles` base is unchanged.
2. Analytics: the `sr-only` data table in `CashflowChart` (shared with the dashboard) and `SavingsRateChart` is wrapped in `<div className="sr-only">` (the class moved from `<table>` to the wrapper), so the table can no longer widen the page (it did at 320/360/1024 px). Still read by screen readers.
3. Savings Rate chart: month labels got `min-w-0` so they split the row evenly like the bar columns. Near 1024 px the card is its narrowest (~300 px) and the labels could not shrink below their text width, so they drifted from their bars (up to ~4 px with a wider font) and the row could outgrow the plot. Chart design unchanged. The dashboard `CashflowChart` has the same label markup but is 2/3 wide and showed no problem, so it was left alone.

## Known gaps / debt
- Analytics: read-only, no period selector (the contract has `months` 1–12 but the page always asks for 6); `CashflowChart` uses a fixed ₹50,000 gridline step, so very large incomes or 12 months would draw many gridlines (not checked); month labels have no year, so a window crossing a year boundary reads "Dec, Jan"; the highest-spend / best-saving cards assume the backend provides them; the in-progress month counts toward the averages (open question for Madhav); the category heatmap tint uses CSS `color-mix` (modern browsers only); visual check was only done in a stub harness (headless Chromium, 1280px and 390px, project Tailwind CSS, no Next.js, no web fonts, stub icons): it caught and fixed a mobile sideways overflow (grid needs `grid-cols-1`) and a misleading heatmap tint; the real app in a real browser is still unchecked.
- No tests; no auth; no write operations (no POST/PATCH helper in `apiFetch`); responses are cast, not validated.
- Leaks: read-only, no "dismiss / I use this" (needs write support); `interest` and `fees` kinds exist in the contract but nothing in the mock produces them (need card/bank statement data); thresholds (20 % delivery mark-up, 125 % spike factor, severity cut-offs) are constants at the top of `mocks/leaks.ts` and are assumptions; the dashboard card's total covers only the top 3 leaks, the page shows all.
- Transactions filter URLs carry empty params (`?q=&type=…`) after submit — harmless, parser ignores them.
- Category filter validated only by slug format; unknown id shows "Unknown category" and an empty result.
- `formatINR` uses 0 fraction digits — revisit if backend sends paise.
- `NEXT_PUBLIC_*` vars are build-time; restart dev after changing.

## Recommended next tasks
1. Run `npm install && npm run build && npm run lint` and fix whatever they report (still never run; this now includes the Leaks files).
2. Get Madhav's confirmation of the Transactions **and** Leaks contracts (open questions in both docs) and try `NEXT_PUBLIC_USE_MOCKS=false`.
3. Get Madhav's answers to the open questions in `docs/analytics-api-contract.md` (routes, current-month handling, savings-rate convention) and adjust `PATHS` in `services/analytics.ts`.
4. Next feature: **Calendar** (reuse `UpcomingBill`; the mock already has bills, and December's paid bills reappear as January) or **Forecast** (can build on `buildAnalytics` monthly trends).
5. Later: recategorise a transaction and dismiss a leak (both need a PATCH/POST helper in `apiFetch`, optimistic UI and error handling).
