/** FastAPI response contracts (camelCase JSON). Money is a decimal INR string. */
export type IsoDate = string;
export type YearMonth = string;
export type Rupees = string;
export type HealthBand = "critical" | "fragile" | "steady" | "strong";

export interface HealthFactor {
  id: string;
  label: string;
  score: number;
  note: string;
}

export interface HealthScore {
  score: number;
  band: HealthBand;
  changeFromLastMonth: number | null;
  factors: HealthFactor[];
}

export interface MonthSummary {
  month: YearMonth;
  income: Rupees;
  expenses: Rupees;
  investments: Rupees;
  savingsRate: number | null;
}

export interface CashflowPoint {
  month: YearMonth;
  income: Rupees;
  expenses: Rupees;
}

export interface CategorySpend {
  categoryId: string | null;
  category: string;
  amount: Rupees;
  share: number;
  changeVsLastMonth: number | null;
}

export type BillStatus = "overdue" | "due_soon" | "scheduled";

export interface UpcomingBill {
  id: string;
  recurringPaymentId: string;
  name: string;
  kind: "rent" | "emi" | "sip" | "bill" | "subscription" | "insurance" | "other";
  dueDate: IsoDate;
  amount: Rupees;
  amountIsEstimate: boolean;
  status: BillStatus;
}

export interface MoneyLeak {
  id: string;
  title: string;
  description: string;
  kind: "subscription" | "fees" | "interest" | "duplicate" | "other";
  estimatedMonthlyLoss: Rupees;
  basis: "actual_cost_change" | "actual_cost" | "possible_duplicate_charge";
}

export interface DashboardOverview {
  asOf: IsoDate;
  currency: "INR";
  availability: {
    healthScore: boolean;
    upcomingBills: boolean;
    leaks: boolean;
    reasons: {
      healthScore: "insufficient_data" | null;
      upcomingBills: "no_tracked_recurring_payments" | null;
      leaks: "insufficient_history" | null;
    };
  };
  healthScore: HealthScore | null;
  thisMonth: MonthSummary;
  netSurplusThisMonth: Rupees;
  cashflow: CashflowPoint[];
  spendingByCategory: CategorySpend[];
  upcomingBills: UpcomingBill[];
  upcomingBillsTotal: Rupees | null;
  leaks: MoneyLeak[];
  leaksMonthlyTotal: Rupees | null;
  algorithmVersion: string;
}

export interface User {
  id: string;
  email: string;
  fullName: string;
  createdAt: string;
}

export interface Account {
  id: string;
  name: string;
  accountType: "savings" | "current" | "credit_card" | "wallet" | "cash" | "loan" | "investment";
  institution: string | null;
  last4: string | null;
  isActive: boolean;
  currentBalance: Rupees | null;
  balanceAsOf: IsoDate | null;
}

export interface FinancialProfile {
  exists: boolean;
  monthlyIncome: Rupees | null;
  incomeType: "salaried" | "self_employed" | "freelance" | "business" | "other" | null;
  dependents: number;
  cityTier: number | null;
  taxRegime: "old" | "new" | null;
  riskAppetite: "low" | "moderate" | "high" | null;
  emergencyFundTargetMonths: number;
  lowBalanceThreshold: Rupees | null;
  createdAt: string | null;
  updatedAt: string | null;
}
