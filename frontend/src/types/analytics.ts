/**
 * API contract types for Analytics.
 *
 * Same rules as `finance.ts`: these are the shapes the frontend EXPECTS from
 * FastAPI (camelCase JSON, amounts in rupees). Full endpoint documentation for
 * the backend lives in `docs/analytics-api-contract.md`.
 *
 * Analytics reuses the dashboard's building blocks instead of inventing new ones:
 * `MonthlyTrendPoint` extends `CashflowPoint` and `CategoryTrend` extends
 * `CategorySpend`, so anything that can draw a dashboard point can draw these.
 * The backend serves the three parts as separate resources (summary, monthly
 * trends, categories); `AnalyticsReport` is just the frontend's combined view of them.
 */
import type { CashflowPoint, CategorySpend, IsoDate, Rupees, YearMonth } from "./finance";

/** Query accepted by all three analytics endpoints. */
export interface AnalyticsQuery {
  /** How many calendar months to look at, ending with the current month. 1–12, default 6. */
  months?: number;
}

/** The single highest-spending month in the period. */
export interface SpendingMonth {
  month: YearMonth;
  expenses: Rupees;
}

/** The month in which the biggest share of income was kept. */
export interface SavingsMonth {
  month: YearMonth;
  /** Ratio, 0.26 = 26%. */
  savingsRate: number;
}

/** Headline numbers for the whole analysed period. */
export interface AnalyticsSummary {
  /** Date the analysis was calculated for. */
  asOf: IsoDate;
  /** First day of the first month analysed. */
  periodStart: IsoDate;
  /** Number of calendar months analysed. 0 = no transactions yet (the UI shows a first-run state). */
  monthsAnalysed: number;
  totalIncome: Rupees;
  totalExpenses: Rupees;
  /** `totalIncome - totalExpenses`. Negative when more was spent than earned. */
  netSavings: Rupees;
  /**
   * `netSavings / totalIncome` as a ratio (0.24 = 24%); negative when overspending.
   * `0` when `totalIncome` is 0 (the UI shows "no income recorded" instead of a percentage).
   */
  savingsRate: number;
  /** `totalIncome / monthsAnalysed`, whole rupees. */
  averageMonthlyIncome: Rupees;
  /** `totalExpenses / monthsAnalysed`, whole rupees. */
  averageMonthlyExpenses: Rupees;
  /** `null` when `monthsAnalysed` is 0. */
  highestSpendingMonth: SpendingMonth | null;
  /** `null` when no month in the period has any income. */
  bestSavingsMonth: SavingsMonth | null;
}

/** One month of income and spending. A `CashflowPoint`, plus what was kept. */
export interface MonthlyTrendPoint extends CashflowPoint {
  /** `income - expenses`; negative in an overspent month. */
  netSavings: Rupees;
  /** `netSavings / income` as a ratio; negative when overspending, `0` when there was no income. */
  savingsRate: number;
}

/** One month of spending in a single category. */
export interface CategoryMonth {
  month: YearMonth;
  amount: Rupees;
}

/**
 * One spending category across the analysed period.
 *
 * The inherited `CategorySpend` fields keep EXACTLY their dashboard meaning, about the
 * LATEST month: `amount` = spent that month, `share` = share of that month's total
 * spending, `changeVsLastMonth` = versus the month before. The `period*` fields cover the
 * whole analysed window.
 */
export interface CategoryTrend extends CategorySpend {
  /** Total spent in this category over the whole period. */
  periodTotal: Rupees;
  /** Share of ALL spending in the period, 0–1. */
  periodShare: number;
  /** `periodTotal / monthsAnalysed`, whole rupees. */
  monthlyAverage: Rupees;
  /** One entry for EVERY month of the period, oldest -> newest, zero where nothing was spent. */
  monthly: CategoryMonth[];
}

/** Everything the Analytics page shows. */
export interface AnalyticsReport {
  summary: AnalyticsSummary;
  /** Oldest -> newest, ending with the current month. No gaps. */
  monthly: MonthlyTrendPoint[];
  /** Expense categories only, biggest `periodTotal` first. */
  categories: CategoryTrend[];
}
