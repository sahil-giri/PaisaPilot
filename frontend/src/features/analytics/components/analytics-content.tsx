import { Inbox } from "lucide-react";
import { EmptyState, Text } from "@/components/ui";
import { CashflowChart } from "@/features/dashboard/components/cashflow-chart";
import { formatFullDate, formatMonthYear } from "@/lib/format";
import { analyticsService } from "@/services/analytics";
import { isMonthInProgress, monthStart } from "../helpers";
import { AnalyticsHighlights } from "./analytics-highlights";
import { AnalyticsSummary } from "./analytics-summary";
import { CategoryBreakdown } from "./category-breakdown";
import { CategoryMonthTable } from "./category-month-table";
import { SavingsRateChart } from "./savings-rate-chart";

/**
 * Async server component: the only place the Analytics page touches data, and it does so
 * through `analyticsService`. Wrapped in <Suspense> by the page so the header and skeleton
 * stream first (required by Cache Components). Every figure comes from the report; nothing
 * here recalculates money.
 */
export async function AnalyticsContent() {
  const { summary, monthly, categories } = await analyticsService.getReport();

  // No transactions to analyse: a true first-run state.
  if (summary.monthsAnalysed === 0 || monthly.length === 0) {
    return (
      <EmptyState
        icon={Inbox}
        title="Nothing to analyse yet"
        description="Analytics are built from your transactions over several months. Once your accounts are connected and have some history, your income, spending and trends will show up here."
      />
    );
  }

  const months = `${summary.monthsAnalysed} ${summary.monthsAnalysed === 1 ? "month" : "months"}`;
  const latestMonth = monthly[monthly.length - 1].month;
  const inProgress = isMonthInProgress(summary.asOf, latestMonth);
  // With a single month, "standout months" would just repeat it.
  const showHighlights = summary.monthsAnalysed >= 2 && Boolean(summary.highestSpendingMonth || summary.bestSavingsMonth);

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
      <Text variant="muted" className="-mt-4 lg:col-span-3">
        Based on {months} of transactions, from {formatMonthYear(summary.periodStart)} to {formatFullDate(summary.asOf)}.
      </Text>

      <AnalyticsSummary summary={summary} className="lg:col-span-3" />

      <CashflowChart points={monthly} className="lg:col-span-2" />
      <SavingsRateChart points={monthly} />

      <CategoryBreakdown
        categories={categories}
        monthsAnalysed={summary.monthsAnalysed}
        latestMonth={latestMonth}
        className={showHighlights ? "lg:col-span-2" : "lg:col-span-3"}
      />
      {showHighlights && <AnalyticsHighlights summary={summary} />}

      {categories.length > 0 && <CategoryMonthTable categories={categories} monthly={monthly} className="lg:col-span-3" />}

      <Text variant="small" className="lg:col-span-3">
        {inProgress &&
          `${formatMonthYear(monthStart(latestMonth))} is still in progress, so its figures run up to ${formatFullDate(summary.asOf)}. `}
        Savings rate is the share of your income left after spending. All figures come from your transactions.
      </Text>
    </div>
  );
}
