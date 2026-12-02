/**
 * API contract types for the dashboard.
 *
 * These are the shapes the frontend EXPECTS from FastAPI. Madhav's Pydantic
 * models should serialise to exactly this JSON (camelCase). If the backend
 * needs to differ, change it here first and the compiler will point at every
 * component affected.
 */

/** Calendar date, "YYYY-MM-DD". */
export type IsoDate = string;
/** Month, "YYYY-MM". */
export type YearMonth = string;
/** Amount in INR rupees (not paise). Decimal precision to be confirmed with backend. */
export type Rupees = number;

export type HealthBand = "critical" | "fragile" | "steady" | "strong";

export interface HealthFactor {
  id: string;
  label: string;
  /** 0–100 */
  score: number;
  /** One plain-language sentence explaining the score. */
  note: string;
}

export interface HealthScore {
  /** 0–100 */
  score: number;
  band: HealthBand;
  /** Points gained/lost versus last month. */
  changeFromLastMonth: number;
  factors: HealthFactor[];
}

export interface MonthSummary {
  month: YearMonth;
  income: Rupees;
  expenses: Rupees;
  /** 0–1 (e.g. 0.26 = 26%) */
  savingsRate: number;
}

export interface CashflowPoint {
  month: YearMonth;
  income: Rupees;
  expenses: Rupees;
}

export interface CategorySpend {
  /** Stable id; matches `Category.id` in `transactions.ts`. */
  categoryId: string;
  /** Display label. */
  category: string;
  amount: Rupees;
  /** Share of this month's total spending, 0–1. */
  share: number;
  /** Change versus last month, as a ratio (0.12 = up 12%). */
  changeVsLastMonth: number;
}

export type BillStatus = "overdue" | "due_soon" | "scheduled";

export interface UpcomingBill {
  id: string;
  name: string;
  dueDate: IsoDate;
  amount: Rupees;
  status: BillStatus;
}

/**
 * What kind of leak this is. `habit` = a recurring behaviour that costs more than it needs to
 * (e.g. frequent delivery orders); `spike` = a category that periodically overshoots a normal month.
 * Full detail (evidence, advice) is in `types/leaks.ts`; `MoneyLeak` is the short form used by the dashboard.
 */
export type LeakKind = "subscription" | "fees" | "interest" | "duplicate" | "habit" | "spike" | "other";

export interface MoneyLeak {
  id: string;
  title: string;
  description: string;
  kind: LeakKind;
  estimatedMonthlyLoss: Rupees;
}

export interface DashboardOverview {
  /** Date the numbers were calculated for. */
  asOf: IsoDate;
  healthScore: HealthScore;
  thisMonth: MonthSummary;
  /** Oldest -> newest, ending with the current month. */
  cashflow: CashflowPoint[];
  spendingByCategory: CategorySpend[];
  upcomingBills: UpcomingBill[];
  leaks: MoneyLeak[];
}
