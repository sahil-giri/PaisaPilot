import { Inbox, ShieldCheck } from "lucide-react";
import { EmptyState, Heading, Text } from "@/components/ui";
import { formatFullDate, formatMonthYear } from "@/lib/format";
import { leaksService } from "@/services/leaks";
import { LeakCard } from "./leak-card";
import { LeaksSummary } from "./leaks-summary";

/**
 * Async server component: the only place the Money Leaks page touches data,
 * and it does so through `leaksService`. Wrapped in <Suspense> by the page so
 * the header and skeleton stream first (required by Cache Components).
 */
export async function LeaksContent() {
  const report = await leaksService.getReport();

  // No transactions to analyse: a true first-run state.
  if (report.monthsAnalysed === 0) {
    return (
      <EmptyState
        icon={Inbox}
        title="Nothing to analyse yet"
        description="Money leaks are found by looking at your transactions over several months. Once your accounts are connected and have some history, they will show up here."
      />
    );
  }

  // Analysed, and genuinely clean.
  if (report.leaks.length === 0) {
    return (
      <EmptyState
        icon={ShieldCheck}
        title="No money leaks found"
        description={`We checked ${report.monthsAnalysed} ${report.monthsAnalysed === 1 ? "month" : "months"} of transactions, from ${formatMonthYear(report.periodStart)}, and nothing stands out. We'll flag anything new as it appears.`}
      />
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <Text variant="muted" className="-mt-4">
        Based on {report.monthsAnalysed} {report.monthsAnalysed === 1 ? "month" : "months"} of transactions, from{" "}
        {formatMonthYear(report.periodStart)} to {formatFullDate(report.asOf)}.
      </Text>

      <LeaksSummary report={report} />

      <section aria-labelledby="leaks-list-heading">
        <Heading id="leaks-list-heading" size="section">
          Where it is going
        </Heading>
        <ul className="mt-4 flex flex-col gap-4">
          {report.leaks.map((leak) => (
            <li key={leak.id}>
              <LeakCard leak={leak} totalMonthlyLoss={report.totalMonthlyLoss} />
            </li>
          ))}
        </ul>
      </section>

      <Text variant="small">
        These are estimates from your transaction history, not a record of fees charged. Each one explains how it was
        worked out, so you can judge whether it applies to you.
      </Text>
    </div>
  );
}
