import type { YearMonth } from "@/types/finance";
import type {
  Category,
  PaymentMethod,
  Transaction,
  TransactionList,
  TransactionQuery,
  TransactionType,
} from "@/types/transactions";

/**
 * Mock data for GET /categories and GET /transactions.
 *
 * Single source of truth for the sample money in the app: the dashboard mock
 * (`mocks/dashboard.ts`) is DERIVED from these transactions, so the Transactions
 * page and the dashboard can never disagree. Each month below is generated from
 * exact per-category totals, so monthly income / spending match the cashflow
 * chart to the rupee. Generation is deterministic (seeded), so the sample data
 * is identical on every render and between server and client.
 */

export const mockCategories: Category[] = [
  { id: "rent", label: "Rent", type: "expense" },
  { id: "emis", label: "EMIs", type: "expense" },
  { id: "food-dining", label: "Food & dining", type: "expense" },
  { id: "groceries", label: "Groceries", type: "expense" },
  { id: "shopping", label: "Shopping", type: "expense" },
  { id: "transport", label: "Transport", type: "expense" },
  { id: "subscriptions", label: "Subscriptions", type: "expense" },
  { id: "other", label: "Other", type: "expense" },
  { id: "salary", label: "Salary", type: "income" },
  { id: "freelance", label: "Freelance", type: "income" },
];

/** Oldest -> newest. The last entry is the "current" month of the sample data. */
export const MOCK_MONTHS: YearMonth[] = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"];
export const MOCK_CURRENT_MONTH: YearMonth = "2026-12";
/** The sample "today", shared by every mock that reports an `asOf` date. */
export const MOCK_AS_OF = "2026-12-28";

/** Monthly totals per category, aligned with MOCK_MONTHS. */
const monthlyTotals: Record<string, number[]> = {
  salary: [110000, 110000, 112000, 112000, 115000, 115000],
  freelance: [8000, 8000, 9000, 9000, 10000, 10000],
  rent: [32000, 32000, 32000, 32000, 32000, 32000],
  emis: [14000, 14000, 14000, 14000, 14000, 14000],
  "food-dining": [10200, 12800, 11000, 13800, 10600, 12500],
  groceries: [9400, 9700, 9600, 9900, 9800, 9500],
  shopping: [5600, 9500, 6200, 10800, 5300, 7000],
  transport: [6300, 6600, 6400, 7100, 6900, 6500],
  subscriptions: [3200, 3200, 3200, 3200, 3200, 3500],
  other: [6300, 8700, 6600, 10700, 6200, 7000],
};

interface Template {
  description: string;
  /** Day of month, 1–28 (every month has these days). */
  day: number;
  /** Relative size within the category's monthly total. */
  weight: number;
  method: PaymentMethod;
  /** Fixed-date items (rent, salary…) never shift; others wobble by a day or two. */
  fixed?: boolean;
}

const templates: Record<string, Template[]> = {
  salary: [{ description: "Salary — Acme Technologies", day: 1, weight: 1, method: "net_banking", fixed: true }],
  freelance: [{ description: "Freelance — design project", day: 18, weight: 1, method: "upi", fixed: true }],
  rent: [{ description: "Rent — Sunrise Apartments", day: 1, weight: 1, method: "net_banking", fixed: true }],
  emis: [{ description: "Home loan EMI — HDFC", day: 15, weight: 1, method: "auto_debit", fixed: true }],
  "food-dining": [
    { description: "Swiggy", day: 3, weight: 1.2, method: "upi" },
    { description: "Zomato", day: 6, weight: 1.4, method: "upi" },
    { description: "Third Wave Coffee", day: 9, weight: 0.6, method: "card" },
    { description: "Swiggy", day: 12, weight: 1.1, method: "upi" },
    { description: "Barbeque Nation", day: 16, weight: 2.4, method: "card" },
    { description: "Zomato", day: 20, weight: 1.3, method: "upi" },
    { description: "Starbucks", day: 24, weight: 0.7, method: "card" },
    { description: "Swiggy", day: 27, weight: 1.2, method: "upi" },
  ],
  groceries: [
    { description: "BigBasket", day: 2, weight: 2.4, method: "upi" },
    { description: "DMart", day: 8, weight: 3.2, method: "card" },
    { description: "Blinkit", day: 14, weight: 1.1, method: "upi" },
    { description: "Zepto", day: 19, weight: 1, method: "upi" },
    { description: "DMart", day: 25, weight: 2.6, method: "card" },
  ],
  shopping: [
    { description: "Amazon", day: 5, weight: 2, method: "card" },
    { description: "Myntra", day: 13, weight: 1.6, method: "card" },
    { description: "Flipkart", day: 22, weight: 1.4, method: "upi" },
  ],
  transport: [
    { description: "Uber", day: 4, weight: 0.9, method: "upi" },
    { description: "Fuel — Indian Oil", day: 7, weight: 2, method: "card" },
    { description: "Ola", day: 11, weight: 0.8, method: "upi" },
    { description: "Metro card recharge", day: 14, weight: 1, method: "upi" },
    { description: "Rapido", day: 18, weight: 0.5, method: "upi" },
    { description: "Fuel — HP", day: 23, weight: 2, method: "card" },
    { description: "Uber", day: 26, weight: 0.9, method: "upi" },
  ],
  subscriptions: [
    { description: "Netflix", day: 6, weight: 1.2, method: "card", fixed: true },
    { description: "Spotify", day: 14, weight: 0.6, method: "card", fixed: true },
    { description: "Disney+ Hotstar", day: 21, weight: 1.2, method: "card", fixed: true },
  ],
  other: [
    { description: "Mobile recharge — Jio", day: 9, weight: 1, method: "upi" },
    { description: "Electricity — BESCOM", day: 12, weight: 1.6, method: "net_banking", fixed: true },
    { description: "Apollo Pharmacy", day: 17, weight: 1, method: "upi" },
    { description: "Gift — Archies", day: 22, weight: 0.9, method: "card" },
  ],
};

// ---- deterministic generation ------------------------------------------------

function hashString(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

/** mulberry32: tiny seeded PRNG, returns floats in [0, 1). */
function seededRandom(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Split `total` across `weights` in whole rupees; the parts always add up to exactly `total`. */
function allocate(total: number, weights: number[]): number[] {
  const sum = weights.reduce((a, b) => a + b, 0);
  const parts = weights.map((w) => Math.round((total * w) / sum));
  const diff = total - parts.reduce((a, b) => a + b, 0);
  const largest = parts.indexOf(Math.max(...parts));
  parts[largest] += diff;
  return parts;
}

const typeById = new Map<string, TransactionType>(mockCategories.map((c) => [c.id, c.type]));

function buildTransactions(): Transaction[] {
  const out: Transaction[] = [];

  MOCK_MONTHS.forEach((month, monthIndex) => {
    for (const [categoryId, totals] of Object.entries(monthlyTotals)) {
      const items = templates[categoryId];
      const random = seededRandom(hashString(`${month}:${categoryId}`));
      const weights = items.map((t) => (t.fixed ? t.weight : t.weight * (0.75 + random() * 0.5)));
      const amounts = allocate(totals[monthIndex], weights);

      items.forEach((t, i) => {
        const wobble = t.fixed ? 0 : Math.round(random() * 2) - 1;
        const day = Math.min(28, Math.max(1, t.day + wobble));
        out.push({
          id: `txn_${month.replace("-", "")}_${categoryId}_${i + 1}`,
          date: `${month}-${String(day).padStart(2, "0")}`,
          description: t.description,
          amount: amounts[i],
          type: typeById.get(categoryId) ?? "expense",
          categoryId,
          paymentMethod: t.method,
        });
      });
    }
  });

  // Newest first, matching the API contract (date desc, then id desc).
  return out.sort(compareNewestFirst);
}

function compareNewestFirst(a: Transaction, b: Transaction): number {
  if (a.date !== b.date) return a.date < b.date ? 1 : -1;
  return a.id < b.id ? 1 : a.id > b.id ? -1 : 0;
}

export const mockTransactions: Transaction[] = buildTransactions();

// ---- query: what the FastAPI endpoint is expected to do -----------------------

export const DEFAULT_PAGE_SIZE = 20;
export const MAX_PAGE_SIZE = 100;

/** Mirrors the behaviour documented for GET /transactions, so mock and real backend behave alike. */
export function queryMockTransactions(all: Transaction[], query: TransactionQuery = {}): TransactionList {
  const needle = query.q?.trim().toLowerCase();
  const matches = all.filter((t) => {
    if (needle && !t.description.toLowerCase().includes(needle)) return false;
    if (query.categoryId && t.categoryId !== query.categoryId) return false;
    if (query.type && t.type !== query.type) return false;
    if (query.dateFrom && t.date < query.dateFrom) return false;
    if (query.dateTo && t.date > query.dateTo) return false;
    return true;
  });

  const pageSize = Math.min(MAX_PAGE_SIZE, Math.max(1, Math.floor(query.pageSize ?? DEFAULT_PAGE_SIZE)));
  const page = Math.max(1, Math.floor(query.page ?? 1));
  const totalItems = matches.length;
  const start = (page - 1) * pageSize;

  let totalIncome = 0;
  let totalExpenses = 0;
  for (const t of matches) {
    if (t.type === "income") totalIncome += t.amount;
    else totalExpenses += t.amount;
  }

  return {
    // A page past the end is an empty page (not an error), like a typical API.
    items: matches.slice(start, start + pageSize),
    page,
    pageSize,
    totalItems,
    totalPages: Math.ceil(totalItems / pageSize),
    summary: { totalIncome, totalExpenses },
  };
}

// ---- helpers for other mocks ---------------------------------------------------

/**
 * Sum of transaction amounts in one month, by direction. Used to derive the dashboard and analytics
 * mocks. Defaults to the mock data; pass `transactions` to run it over any other list.
 */
export function monthTotals(
  month: YearMonth,
  transactions: Transaction[] = mockTransactions,
): { income: number; expenses: number } {
  let income = 0;
  let expenses = 0;
  for (const t of transactions) {
    if (!t.date.startsWith(month)) continue;
    if (t.type === "income") income += t.amount;
    else expenses += t.amount;
  }
  return { income, expenses };
}

/** Expense total per categoryId for one month. Defaults to the mock data, like `monthTotals`. */
export function expensesByCategory(
  month: YearMonth,
  transactions: Transaction[] = mockTransactions,
): Map<string, number> {
  const totals = new Map<string, number>();
  for (const t of transactions) {
    if (t.type !== "expense" || !t.date.startsWith(month)) continue;
    totals.set(t.categoryId, (totals.get(t.categoryId) ?? 0) + t.amount);
  }
  return totals;
}
