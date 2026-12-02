import { Text } from "@/components/ui";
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
  const overview = await dashboardService.getOverview();

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
      <Text variant="muted" className="lg:col-span-3 -mt-4">
        Figures for {formatMonthYear(overview.asOf)}.
      </Text>
      <HealthScoreCard health={overview.healthScore} className="lg:col-span-2" />
      <MonthSummaryCard summary={overview.thisMonth} />
      <CashflowChart points={overview.cashflow} className="lg:col-span-2" />
      <UpcomingBills bills={overview.upcomingBills} />
      <SpendingBreakdown categories={overview.spendingByCategory} className="lg:col-span-2" />
      <LeakHighlights leaks={overview.leaks} />
      <CopilotPrompt className="lg:col-span-3" />
    </div>
  );
}
