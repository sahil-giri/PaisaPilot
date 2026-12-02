import type { CategorySpend, DashboardOverview } from "@/types/finance";
import { savingsRate, toCategorySpend } from "./analytics";
import { mockLeakReport } from "./leaks";
import {
  expensesByCategory,
  mockCategories,
  MOCK_AS_OF,
  MOCK_CURRENT_MONTH,
  MOCK_MONTHS,
  monthTotals,
} from "./transactions";

/**
 * Mock payload for GET /dashboard/overview.
 *
 * Every money figure here is DERIVED from `mocks/transactions.ts` (the same data
 * the Transactions page lists), so totals, categories, the cashflow chart and the
 * transaction list can never contradict each other. The sample "today" is late
 * in December, so December reads as an almost-complete month and the bills below
 * are the next ones coming up (rent, card, electricity and the EMI have all been
 * paid for December already; they appear here for January). `leaks` are the three biggest
 * from `mocks/leaks.ts`, which DETECTS them from the same transactions.
 */

const lastMonth = MOCK_MONTHS[MOCK_MONTHS.length - 2];
const thisMonthSpend = expensesByCategory(MOCK_CURRENT_MONTH);
const lastMonthSpend = expensesByCategory(lastMonth);
const totalSpend = [...thisMonthSpend.values()].reduce((sum, amount) => sum + amount, 0);

const spendingByCategory: CategorySpend[] = mockCategories
  .filter((c) => thisMonthSpend.has(c.id))
  .map((c) => toCategorySpend(c, thisMonthSpend.get(c.id) ?? 0, lastMonthSpend.get(c.id) ?? 0, totalSpend));

const { income } = monthTotals(MOCK_CURRENT_MONTH);

export const mockDashboardOverview: DashboardOverview = {
  asOf: MOCK_AS_OF,
  healthScore: {
    score: 68,
    band: "steady",
    changeFromLastMonth: 4,
    factors: [
      { id: "bill-discipline", label: "Paying bills on time", score: 88, note: "11 of the last 12 bills were paid before the due date." },
      { id: "savings-rate", label: "Savings rate", score: 74, note: "You kept 26% of your income this month." },
      { id: "spending-stability", label: "Spending stability", score: 66, note: "Food and shopping swung more than usual." },
      { id: "debt-load", label: "Debt load", score: 58, note: "EMIs take 11% of your income; a card balance is revolving." },
      { id: "emergency-fund", label: "Emergency fund", score: 49, note: "Savings cover about 2.4 months of expenses; aim for 6." },
    ],
  },
  thisMonth: {
    month: MOCK_CURRENT_MONTH,
    income,
    expenses: totalSpend,
    savingsRate: savingsRate(income, totalSpend),
  },
  cashflow: MOCK_MONTHS.map((month) => ({ month, ...monthTotals(month) })),
  spendingByCategory,
  upcomingBills: [
    { id: "bill-internet", name: "Broadband", dueDate: "2026-12-26", amount: 1179, status: "overdue" },
    { id: "bill-rent", name: "Rent", dueDate: "2027-01-01", amount: 32000, status: "due_soon" },
    { id: "bill-card", name: "Credit card statement", dueDate: "2027-01-04", amount: 18420, status: "due_soon" },
    { id: "bill-electricity", name: "Electricity", dueDate: "2027-01-12", amount: 2150, status: "scheduled" },
    { id: "bill-emi", name: "Home loan EMI", dueDate: "2027-01-15", amount: 14000, status: "scheduled" },
  ],
  leaks: mockLeakReport.leaks
    .slice(0, 3)
    .map(({ id, title, description, kind, estimatedMonthlyLoss }) => ({ id, title, description, kind, estimatedMonthlyLoss })),
};
