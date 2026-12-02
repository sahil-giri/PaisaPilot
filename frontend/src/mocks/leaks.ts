import { formatINR, formatMonthShort } from "@/lib/format";
import type { IsoDate, LeakKind, YearMonth } from "@/types/finance";
import type { LeakDetail, LeakEvidence, LeakReport, LeakSeverity } from "@/types/leaks";
import type { Category, Transaction } from "@/types/transactions";
import { MOCK_AS_OF, mockCategories, mockTransactions } from "./transactions";

/**
 * Mock for GET /leaks.
 *
 * `detectLeaks` is a plain function over transactions: it is both the mock AND a
 * readable reference for what the backend should compute (see docs/leaks-api-contract.md).
 * Because the sample leaks are DETECTED from `mocks/transactions.ts`, the Leaks page,
 * the dashboard card and the Transactions list always agree.
 *
 * Only patterns the transaction data can actually support are detected. Credit-card
 * interest and bank fees need statement data the transactions do not carry, so the
 * `interest` and `fees` kinds exist in the contract but never fire in the mock.
 */

// ---- tunable rules ------------------------------------------------------------

/** Delivery, packaging and platform fees are assumed to add about a fifth to menu prices. */
const DELIVERY_FEE_SHARE = 0.2;
/** Delivery counts as a habit from this many orders a month (on average). */
const DELIVERY_MIN_ORDERS_PER_MONTH = 4;
/** A month is a "spike" when it is this far above the category's median month… */
const SPIKE_FACTOR = 1.25;
/** …and at least this many rupees above it. */
const SPIKE_MIN_EXCESS = 1000;
/** Need this much history before "typical month" means anything. */
const SPIKE_MIN_MONTHS = 4;
/** Repeat charges below this are ignored when looking for duplicates. */
const DUPLICATE_MIN_AMOUNT = 200;
/** Severity by yearly cost. */
const HIGH_ANNUAL = 15_000;
const MEDIUM_ANNUAL = 6_000;
const MAX_EVIDENCE = 8;

const STREAMING = /netflix|hotstar|prime video|zee5|sonyliv|jiocinema/i;
const DELIVERY_APP = /swiggy|zomato|eatsure/i;

// ---- helpers ------------------------------------------------------------------

const monthOf = (d: IsoDate): YearMonth => d.slice(0, 7);
const dayNumber = (d: IsoDate) => Math.round(Date.parse(`${d}T00:00:00Z`) / 86_400_000);
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** "A", "A and B", "A, B and C". */
function joinNames(names: string[]): string {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

function newestFirst(a: Transaction, b: Transaction): number {
  if (a.date !== b.date) return a.date < b.date ? 1 : -1;
  return a.id < b.id ? 1 : a.id > b.id ? -1 : 0;
}

function toEvidence(t: Transaction): LeakEvidence {
  return { transactionId: t.id, date: t.date, description: t.description, amount: t.amount };
}

function severityFor(annualLoss: number): LeakSeverity {
  if (annualLoss >= HIGH_ANNUAL) return "high";
  if (annualLoss >= MEDIUM_ANNUAL) return "medium";
  return "low";
}

interface LeakInput {
  id: string;
  title: string;
  description: string;
  kind: LeakKind;
  monthlyLoss: number;
  categoryId?: string;
  basis: string;
  suggestion: string;
  transactions: Transaction[];
}

function makeLeak(input: LeakInput): LeakDetail {
  const estimatedMonthlyLoss = Math.round(input.monthlyLoss);
  const estimatedAnnualLoss = estimatedMonthlyLoss * 12;
  const ordered = [...input.transactions].sort(newestFirst);
  const leak: LeakDetail = {
    id: input.id,
    title: input.title,
    description: input.description,
    kind: input.kind,
    estimatedMonthlyLoss,
    estimatedAnnualLoss,
    severity: severityFor(estimatedAnnualLoss),
    basis: input.basis,
    suggestion: input.suggestion,
    occurrences: ordered.length,
    evidence: ordered.slice(0, MAX_EVIDENCE).map(toEvidence),
  };
  if (input.categoryId) leak.categoryId = input.categoryId;
  return leak;
}

interface Context {
  expenses: Transaction[];
  /** Every calendar month that has transactions, oldest first. */
  months: YearMonth[];
  categoryLabel: (id: string) => string;
}

// ---- detectors ----------------------------------------------------------------

/** Two or more video-streaming services renewing at once: one of them is the avoidable cost. */
function detectOverlappingStreaming({ expenses }: Context): LeakDetail | null {
  const streaming = expenses.filter((t) => t.categoryId === "subscriptions" && STREAMING.test(t.description));
  if (streaming.length === 0) return null;

  const latestMonth = streaming.map((t) => monthOf(t.date)).sort().at(-1)!;
  const charges = streaming.filter((t) => monthOf(t.date) === latestMonth);
  const byService = new Map<string, number>();
  for (const t of charges) byService.set(t.description, (byService.get(t.description) ?? 0) + t.amount);
  if (byService.size < 2) return null;

  const names = [...byService.keys()];
  const together = sum([...byService.values()]);
  const cheapest = Math.min(...byService.values());

  return makeLeak({
    id: "subscription-overlap",
    title: "Overlapping streaming subscriptions",
    description: `${joinNames(names)} ${names.length === 2 ? "both" : "all"} renew every month, ${formatINR(together)} together in ${formatMonthShort(latestMonth)}.`,
    kind: "subscription",
    monthlyLoss: cheapest,
    categoryId: "subscriptions",
    basis: `Counted the cheapest of the ${byService.size} video services charged in ${formatMonthShort(latestMonth)} as avoidable, because most people only watch one or two at a time. Whether you actually use each one is something only you know.`,
    suggestion: "Keep the service you watch most and pause the rest; you can resubscribe for a month when a show you want arrives.",
    transactions: charges,
  });
}

/** Frequent food-delivery orders: the fees and mark-up on top of menu prices are the leak. */
function detectDeliveryHabit({ expenses, months }: Context): LeakDetail | null {
  const orders = expenses.filter((t) => t.categoryId === "food-dining" && DELIVERY_APP.test(t.description));
  const monthCount = months.length;
  if (monthCount === 0 || orders.length / monthCount < DELIVERY_MIN_ORDERS_PER_MONTH) return null;

  const latestMonth = months[monthCount - 1];
  const latest = orders.filter((t) => monthOf(t.date) === latestMonth);
  const averageSpend = sum(orders.map((t) => t.amount)) / monthCount;
  const apps = [...new Set(orders.map((t) => t.description))].sort();

  return makeLeak({
    id: "delivery-habit",
    title: "Frequent food-delivery orders",
    description: `You ordered from ${joinNames(apps)} ${latest.length} times in ${formatMonthShort(latestMonth)} (${formatINR(sum(latest.map((t) => t.amount)))}) and spend about ${formatINR(averageSpend)} a month on delivery.`,
    kind: "habit",
    monthlyLoss: averageSpend * DELIVERY_FEE_SHARE,
    categoryId: "food-dining",
    basis: `Assumes delivery, packaging and platform fees add about ${Math.round(DELIVERY_FEE_SHARE * 100)}% to what the same food costs at the restaurant or at home, applied to your average monthly delivery spend over ${monthCount} months. It is an estimate, not a total of fees paid.`,
    suggestion: "Cook or pick up a couple of these orders each month, or use a delivery membership if you order this often anyway.",
    transactions: orders,
  });
}

/** A category that periodically overshoots a normal month: the overshoot is the leak. */
function detectSpikes({ expenses, months, categoryLabel }: Context): LeakDetail[] {
  if (months.length < SPIKE_MIN_MONTHS) return [];

  const byCategory = new Map<string, Transaction[]>();
  for (const t of expenses) byCategory.set(t.categoryId, [...(byCategory.get(t.categoryId) ?? []), t]);

  const leaks: LeakDetail[] = [];
  for (const [categoryId, txns] of byCategory) {
    const totals = months.map((m) => sum(txns.filter((t) => monthOf(t.date) === m).map((t) => t.amount)));
    const typical = median(totals);
    const spikes = months
      .map((month, i) => ({ month, excess: totals[i] - typical, total: totals[i] }))
      .filter((s) => s.total > typical * SPIKE_FACTOR && s.excess >= SPIKE_MIN_EXCESS);
    if (spikes.length === 0) continue;

    const label = categoryLabel(categoryId);
    const spikeMonths = new Set(spikes.map((s) => s.month));
    const excessText = joinNames(spikes.map((s) => `${formatINR(s.excess)} in ${formatMonthShort(s.month)}`));

    leaks.push(
      makeLeak({
        id: `spike-${categoryId}`,
        title: `${label} spending jumped in ${spikes.length} of ${months.length} months`,
        description: `In the ${label} category a typical month is about ${formatINR(typical)}, but it ran over by ${excessText}.`,
        kind: "spike",
        monthlyLoss: sum(spikes.map((s) => s.excess)) / months.length,
        categoryId,
        basis: `Compared each month with your median ${label.toLowerCase()} month over ${months.length} months. Only months more than ${Math.round((SPIKE_FACTOR - 1) * 100)}% above it, and at least ${formatINR(SPIKE_MIN_EXCESS)} over, count. The monthly figure spreads those overshoots across all ${months.length} months. Some of it may have been planned.`,
        suggestion: `Try a monthly cap of about ${formatINR(typical)} for ${label.toLowerCase()} spending, and plan big purchases ahead.`,
        transactions: txns.filter((t) => spikeMonths.has(monthOf(t.date))),
      }),
    );
  }
  return leaks;
}

/** The same merchant charging the same amount twice within a day: probably a mistake. */
function detectDuplicates({ expenses, months }: Context): LeakDetail | null {
  if (months.length === 0) return null;

  const groups = new Map<string, Transaction[]>();
  for (const t of expenses) {
    if (t.amount < DUPLICATE_MIN_AMOUNT) continue;
    const key = `${t.description}|${t.amount}`;
    groups.set(key, [...(groups.get(key) ?? []), t]);
  }

  const involved = new Map<string, Transaction>();
  const repeats: Transaction[] = [];
  for (const group of groups.values()) {
    const ordered = [...group].sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : a.id < b.id ? -1 : 1));
    for (let i = 1; i < ordered.length; i++) {
      if (dayNumber(ordered[i].date) - dayNumber(ordered[i - 1].date) <= 1) {
        involved.set(ordered[i - 1].id, ordered[i - 1]);
        involved.set(ordered[i].id, ordered[i]);
        repeats.push(ordered[i]);
      }
    }
  }
  if (repeats.length === 0) return null;

  const total = sum(repeats.map((t) => t.amount));
  return makeLeak({
    id: "duplicate-charges",
    title: "Possible duplicate charges",
    description: `${repeats.length} ${repeats.length === 1 ? "charge repeats" : "charges repeat"} an identical payment made a day earlier or the same day, ${formatINR(total)} in all.`,
    kind: "duplicate",
    monthlyLoss: total / months.length,
    basis: `Looked for the same merchant and the same amount (${formatINR(DUPLICATE_MIN_AMOUNT)} or more) charged on the same or consecutive days. The repeat charge is counted as lost, averaged over ${months.length} months. Some may be intentional.`,
    suggestion: "Check these with the merchant or your bank and ask for a refund of any you did not mean to make.",
    transactions: [...involved.values()],
  });
}

// ---- report -------------------------------------------------------------------

/** Analyse transactions and build the `GET /leaks` payload. */
export function detectLeaks(transactions: Transaction[], categories: Category[], asOf: IsoDate): LeakReport {
  const labels = new Map(categories.map((c) => [c.id, c.label]));
  const months = [...new Set(transactions.map((t) => monthOf(t.date)))].sort();
  const context: Context = {
    expenses: transactions.filter((t) => t.type === "expense"),
    months,
    categoryLabel: (id) => labels.get(id) ?? id,
  };

  const leaks = [
    detectOverlappingStreaming(context),
    detectDeliveryHabit(context),
    ...detectSpikes(context),
    detectDuplicates(context),
  ]
    .filter((l): l is LeakDetail => l !== null)
    .sort((a, b) => b.estimatedMonthlyLoss - a.estimatedMonthlyLoss || (a.id < b.id ? -1 : 1));

  const totalMonthlyLoss = sum(leaks.map((l) => l.estimatedMonthlyLoss));
  return {
    asOf,
    periodStart: `${months[0] ?? monthOf(asOf)}-01`,
    monthsAnalysed: months.length,
    totalMonthlyLoss,
    totalAnnualLoss: totalMonthlyLoss * 12,
    leaks,
  };
}

export const mockLeakReport: LeakReport = detectLeaks(mockTransactions, mockCategories, MOCK_AS_OF);
