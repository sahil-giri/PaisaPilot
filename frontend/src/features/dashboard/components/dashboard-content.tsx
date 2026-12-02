import { EmptyState, ErrorState, Text } from "@/components/ui";
import { ApiError } from "@/lib/api/client";
import { formatMonthYear } from "@/lib/format";
import { dashboardService } from "@/services/dashboard";
import { CashflowChart } from "./cashflow-chart";
import { CopilotPrompt } from "./copilot-prompt";
import { HealthScoreCard } from "./health-score-card";
import { LeakHighlights } from "./leak-highlights";
import { MonthSummaryCard } from "./month-summary-card";
import { SpendingBreakdown } from "./spending-breakdown";
import { UpcomingBills } from "./upcoming-bills";

/**
 * Async server component: the only place the dashboard touches data, and it
 * does so through `dashboardService`. Wrapped in <Suspense> by the page so
 * the shell and skeleton stream first (required by Cache Components).
 */
export async function DashboardContent() {
  let overview;
  try {
    overview = await dashboardService.getOverview();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return <ErrorState title="Could not load your dashboard" description="Reload the page to try again." />;
  }

  return (
    <div className="grid gap-5 lg:grid-cols-3">
      <Text variant="muted" className="lg:col-span-3 -mt-4">
        Figures for {formatMonthYear(overview.asOf)}.
      </Text>
      {overview.healthScore
        ? <HealthScoreCard health={overview.healthScore} className="lg:col-span-2" />
        : <EmptyState title="Financial health score unavailable" description="More financial data is needed to calculate your score." className="lg:col-span-2" />}
      <MonthSummaryCard summary={overview.thisMonth} surplus={overview.netSurplusThisMonth} />
      <CashflowChart points={overview.cashflow} className="lg:col-span-2" />
      <UpcomingBills bills={overview.upcomingBills} total={overview.upcomingBillsTotal} />
      <SpendingBreakdown categories={overview.spendingByCategory} className="lg:col-span-2" />
      <LeakHighlights leaks={overview.leaks} total={overview.leaksMonthlyTotal} />
      <CopilotPrompt className="lg:col-span-3" />
    </div>
  );
}
