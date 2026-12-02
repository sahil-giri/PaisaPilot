import { Amount, Card, CardBody } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { AnalyticsSummary as Summary } from "@/types/analytics";
import { formatRate } from "../helpers";

/** Headline totals for the whole period. Every number is taken from the API response as-is. */
export function AnalyticsSummary({ summary, className }: { summary: Summary; className?: string }) {
  const saved = summary.netSavings >= 0;
  const hasIncome = summary.totalIncome > 0;
  const months = summary.monthsAnalysed === 1 ? "month" : "months";
  // Bar fill for the savings rate: 0–100% of income.
  const rateFill = Math.min(Math.max(summary.savingsRate, 0), 1) * 100;

  return (
    <dl className={cn("grid grid-cols-2 gap-4 lg:grid-cols-4", className)}>
      <Card as="div">
        <CardBody className="p-4">
          <dt className="text-sm text-muted">Money in</dt>
          <dd className="mt-1">
            <Amount value={summary.totalIncome} className="text-xl text-gain-600 sm:text-2xl" />
          </dd>
          <dd className="mt-1 text-xs text-muted">
            about <Amount value={summary.averageMonthlyIncome} className="text-xs text-ink-soft" /> a month
          </dd>
        </CardBody>
      </Card>

      <Card as="div">
        <CardBody className="p-4">
          <dt className="text-sm text-muted">Money out</dt>
          <dd className="mt-1">
            <Amount value={summary.totalExpenses} className="text-xl sm:text-2xl" />
          </dd>
          <dd className="mt-1 text-xs text-muted">
            about <Amount value={summary.averageMonthlyExpenses} className="text-xs text-ink-soft" /> a month
          </dd>
        </CardBody>
      </Card>

      <Card as="div">
        <CardBody className="p-4">
          <dt className="text-sm text-muted">{saved ? "Saved" : "Overspent"}</dt>
          <dd className="mt-1">
            <Amount
              value={Math.abs(summary.netSavings)}
              className={cn("text-xl sm:text-2xl", saved ? "text-gain-600" : "text-loss-600")}
            />
          </dd>
          <dd className="mt-1 text-xs text-muted">
            over {summary.monthsAnalysed} {months}
          </dd>
        </CardBody>
      </Card>

      <Card as="div">
        <CardBody className="p-4">
          <dt className="text-sm text-muted">Savings rate</dt>
          {hasIncome ? (
            <>
              <dd className="mt-1">
                <span
                  className={cn(
                    "tabular font-display text-xl font-semibold sm:text-2xl",
                    saved ? "text-gain-600" : "text-loss-600",
                  )}
                >
                  {formatRate(summary.savingsRate)}
                </span>
              </dd>
              <dd className="mt-2">
                <div className="h-1.5 overflow-hidden rounded-full bg-paper" aria-hidden="true">
                  <div className="h-full rounded-full bg-gain-600" style={{ width: `${rateFill}%` }} />
                </div>
                <span className="mt-1.5 block text-xs text-muted">
                  {saved ? "of your income was kept" : "You spent more than you earned"}
                </span>
              </dd>
            </>
          ) : (
            <>
              <dd className="mt-1 font-display text-xl font-semibold text-muted sm:text-2xl">&mdash;</dd>
              <dd className="mt-1 text-xs text-muted">No income recorded in this period</dd>
            </>
          )}
        </CardBody>
      </Card>
    </dl>
  );
}
