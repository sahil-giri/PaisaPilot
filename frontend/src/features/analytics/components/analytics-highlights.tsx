import { Amount, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatMonthYear } from "@/lib/format";
import type { AnalyticsSummary } from "@/types/analytics";
import { formatRate, monthStart } from "../helpers";

/** Two standout months, as chosen by the API. Renders nothing when neither exists. */
export function AnalyticsHighlights({ summary, className }: { summary: AnalyticsSummary; className?: string }) {
  const { highestSpendingMonth, bestSavingsMonth } = summary;
  if (!highestSpendingMonth && !bestSavingsMonth) return null;

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Standout months</CardTitle>
          <CardDescription>Your extremes over this period.</CardDescription>
        </div>
      </CardHeader>
      <CardBody>
        <dl className="divide-y divide-line">
          {highestSpendingMonth && (
            <div className="py-3 first:pt-0 last:pb-0">
              <dt className="text-sm text-muted">Most spent</dt>
              <dd className="mt-0.5 font-display text-base font-semibold">
                {formatMonthYear(monthStart(highestSpendingMonth.month))}
              </dd>
              <dd className="text-sm text-ink-soft">
                <Amount value={highestSpendingMonth.expenses} className="text-sm text-ink" /> went out
              </dd>
            </div>
          )}
          {bestSavingsMonth && (
            <div className="py-3 first:pt-0 last:pb-0">
              <dt className="text-sm text-muted">Best month for saving</dt>
              <dd className="mt-0.5 font-display text-base font-semibold">
                {formatMonthYear(monthStart(bestSavingsMonth.month))}
              </dd>
              <dd className="text-sm text-ink-soft">
                {formatRate(bestSavingsMonth.savingsRate)} of your income was kept
              </dd>
            </div>
          )}
        </dl>
      </CardBody>
    </Card>
  );
}
