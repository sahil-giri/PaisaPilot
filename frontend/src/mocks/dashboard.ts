import type { CategorySpend, DashboardOverview } from "@/types/finance";

/**
 * Mock payload for GET /dashboard/overview.
 * Numbers are internally consistent (categories sum to this month's expenses)
 * so charts and totals never contradict each other on screen.
 */

const categoryAmounts: Array<[string, number, number]> = [
  // [category, amount, change vs last month]
  ["Rent", 32000, 0],
  ["EMIs", 14000, 0],
  ["Food & dining", 12500, 0.18],
  ["Groceries", 9500, -0.04],
  ["Shopping", 7000, 0.31],
  ["Other", 7000, 0.02],
  ["Transport", 6500, -0.07],
  ["Subscriptions", 3500, 0.09],
];

const totalSpend = categoryAmounts.reduce((sum, [, amount]) => sum + amount, 0);

const spendingByCategory: CategorySpend[] = categoryAmounts.map(([category, amount, change]) => ({
  category,
  amount,
  share: amount / totalSpend,
  changeVsLastMonth: change,
}));

const income = 125000;

export const mockDashboardOverview: DashboardOverview = {
  asOf: "2026-12-02",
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
    month: "2026-12",
    income,
    expenses: totalSpend,
    savingsRate: (income - totalSpend) / income,
  },
  cashflow: [
    { month: "2026-07", income: 118000, expenses: 87000 },
    { month: "2026-08", income: 118000, expenses: 96500 },
    { month: "2026-09", income: 121000, expenses: 89000 },
    { month: "2026-10", income: 121000, expenses: 101500 },
    { month: "2026-11", income: 125000, expenses: 88000 },
    { month: "2026-12", income, expenses: totalSpend },
  ],
  spendingByCategory,
  upcomingBills: [
    { id: "bill-internet", name: "Broadband", dueDate: "2026-12-01", amount: 1179, status: "overdue" },
    { id: "bill-rent", name: "Rent", dueDate: "2026-12-05", amount: 32000, status: "due_soon" },
    { id: "bill-card", name: "Credit card statement", dueDate: "2026-12-08", amount: 18420, status: "due_soon" },
    { id: "bill-electricity", name: "Electricity", dueDate: "2026-12-12", amount: 2150, status: "scheduled" },
    { id: "bill-emi", name: "Home loan EMI", dueDate: "2026-12-15", amount: 14000, status: "scheduled" },
  ],
  leaks: [
    {
      id: "leak-card-interest",
      title: "Interest on your credit card balance",
      description: "You carried a balance for the third month in a row.",
      kind: "interest",
      estimatedMonthlyLoss: 1840,
    },
    {
      id: "leak-subscriptions",
      title: "Streaming apps you haven't opened in 60 days",
      description: "Three subscriptions renew every month.",
      kind: "subscription",
      estimatedMonthlyLoss: 1147,
    },
    {
      id: "leak-bank-fees",
      title: "ATM and SMS charges",
      description: "Small fees from two accounts add up across the year.",
      kind: "fees",
      estimatedMonthlyLoss: 354,
    },
  ],
};
