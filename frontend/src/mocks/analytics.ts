import type { CategorySpend, IsoDate, YearMonth } from "@/types/finance";
import type {
  AnalyticsReport,
  CategoryTrend,
  MonthlyTrendPoint,
  SavingsMonth,
  SpendingMonth,
} from "@/types/analytics";
import type { Category, Transaction } from "@/types/transactions";
import { expensesByCategory, monthTotals } from "./transactions";

/**
 * Mock for the Analytics endpoints (summary, monthly trends, categories).
 *
 * `buildAnalytics` is a plain function over transactions: it is both the mock AND a
 * readable reference for what the backend should compute (see docs/analytics-api-contract.md).
 * Everything is DERIVED from the transactions (`mocks/transactions.ts`), the same source as
 * the dashboard and Transactions mocks, so the three screens can never disagree. The summary
 * is built FROM the monthly points, so its totals tie to the monthly chart to the rupee.
 *
 * `savingsRate` and `toCategorySpend` are the single definitions of those formulas; the
 * dashboard mock uses them too.
 */

// ---- shared formulas ------------------------------------------------------------

/** Share of income kept, as a ratio. Negative when overspending; 0 when there was no income. */
export function savingsRate(income: number, expenses: number): number {
  return income > 0 ? (income - expenses) / income : 0;
}

/**
 * One category's `CategorySpend` for a month: `amount` spent, its `share` of that month's
 * `totalSpend`, and the change against `previousAmount` (last month's spend). A category with
 * no spend last month reports no change (0), not infinity.
 */
export function toCategorySpend(
  category: Category,
  amount: number,
  previousAmount: number,
  totalSpend: number,
): CategorySpend {
  return {
    categoryId: category.id,
    category: category.label,
    amount,
    share: totalSpend > 0 ? amount / totalSpend : 0,
    changeVsLastMonth: previousAmount > 0 ? (amount - previousAmount) / previousAmount : 0,
  };
}

// ---- helpers --------------------------------------------------------------------

const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
const monthOf = (d: IsoDate): YearMonth => d.slice(0, 7);

/** The `count` calendar months ending with the month of `asOf`, oldest first. */
function lastMonths(asOf: IsoDate, count: number): YearMonth[] {
  const year = Number(asOf.slice(0, 4));
  const monthIndex = Number(asOf.slice(5, 7)) - 1;
  return Array.from({ length: count }, (_, i) => {
    const d = new Date(Date.UTC(year, monthIndex - (count - 1 - i), 1));
    return d.toISOString().slice(0, 7);
  });
}

// ---- the report -----------------------------------------------------------------

export function buildAnalytics(
  transactions: Transaction[],
  categories: Category[],
  asOf: IsoDate,
  months: number,
): AnalyticsReport {
  // The window is the last `months` calendar months, minus any before the first transaction.
  // Months inside the window with no transactions stay in (as zeros), so the chart has no gaps.
  const firstTransactionMonth = transactions.map((t) => monthOf(t.date)).sort()[0];
  const window = firstTransactionMonth ? lastMonths(asOf, months).filter((m) => m >= firstTransactionMonth) : [];

  const monthly: MonthlyTrendPoint[] = window.map((month) => {
    const { income, expenses } = monthTotals(month, transactions);
    return { month, income, expenses, netSavings: income - expenses, savingsRate: savingsRate(income, expenses) };
  });

  const monthsAnalysed = monthly.length;
  const totalIncome = sum(monthly.map((p) => p.income));
  const totalExpenses = sum(monthly.map((p) => p.expenses));

  const highest = monthly.reduce<SpendingMonth | null>(
    (best, p) => (p.expenses > 0 && (!best || p.expenses > best.expenses) ? { month: p.month, expenses: p.expenses } : best),
    null,
  );
  const bestSavings = monthly.reduce<SavingsMonth | null>(
    (best, p) => (p.income > 0 && (!best || p.savingsRate > best.savingsRate) ? { month: p.month, savingsRate: p.savingsRate } : best),
    null,
  );

  // Categories: latest-month figures (identical to the dashboard's) plus whole-period figures.
  const latest = window[window.length - 1];
  const previous = window[window.length - 2];
  const latestSpend = latest ? expensesByCategory(latest, transactions) : new Map<string, number>();
  const previousSpend = previous ? expensesByCategory(previous, transactions) : new Map<string, number>();
  const latestTotal = sum([...latestSpend.values()]);
  const spendByMonth = new Map(window.map((m) => [m, expensesByCategory(m, transactions)]));

  const categoryTrends: CategoryTrend[] = categories
    .filter((c) => c.type === "expense")
    .map((c) => {
      const monthlyAmounts = window.map((month) => ({ month, amount: spendByMonth.get(month)?.get(c.id) ?? 0 }));
      const periodTotal = sum(monthlyAmounts.map((m) => m.amount));
      return {
        ...toCategorySpend(c, latestSpend.get(c.id) ?? 0, previousSpend.get(c.id) ?? 0, latestTotal),
        periodTotal,
        periodShare: totalExpenses > 0 ? periodTotal / totalExpenses : 0,
        monthlyAverage: monthsAnalysed > 0 ? Math.round(periodTotal / monthsAnalysed) : 0,
        monthly: monthlyAmounts,
      };
    })
    .filter((c) => c.periodTotal > 0)
    .sort((a, b) => b.periodTotal - a.periodTotal || (a.categoryId < b.categoryId ? -1 : 1));

  return {
    summary: {
      asOf,
      periodStart: window.length > 0 ? `${window[0]}-01` : asOf,
      monthsAnalysed,
      totalIncome,
      totalExpenses,
      netSavings: totalIncome - totalExpenses,
      savingsRate: savingsRate(totalIncome, totalExpenses),
      averageMonthlyIncome: monthsAnalysed > 0 ? Math.round(totalIncome / monthsAnalysed) : 0,
      averageMonthlyExpenses: monthsAnalysed > 0 ? Math.round(totalExpenses / monthsAnalysed) : 0,
      highestSpendingMonth: highest,
      bestSavingsMonth: bestSavings,
    },
    monthly,
    categories: categoryTrends,
  };
}
