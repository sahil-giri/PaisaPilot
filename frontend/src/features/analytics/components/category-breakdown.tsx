import { Amount, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { Change } from "@/features/dashboard/components/spending-breakdown";
import { cn } from "@/lib/cn";
import { formatMonthShort } from "@/lib/format";
import type { CategoryTrend } from "@/types/analytics";
import type { YearMonth } from "@/types/finance";
import { formatShare } from "../helpers";

/**
 * Where the money went over the whole period, biggest first. The bar and share are the
 * period's (`periodTotal`, `periodShare`); the small line on the right is the latest month
 * and how it moved, using the inherited `CategorySpend` fields exactly as the dashboard does.
 */
export function CategoryBreakdown({
  categories,
  monthsAnalysed,
  latestMonth,
  className,
}: {
  categories: CategoryTrend[];
  monthsAnalysed: number;
  latestMonth: YearMonth;
  className?: string;
}) {
  const sorted = [...categories].sort((a, b) => b.periodTotal - a.periodTotal);
  const max = sorted[0]?.periodTotal ?? 1;
  const latest = formatMonthShort(latestMonth);

  return (
    <Card className={cn(className)}>
      <CardHeader>
        <div>
          <CardTitle>Where your money went</CardTitle>
          <CardDescription>
            Spending by category over {monthsAnalysed} {monthsAnalysed === 1 ? "month" : "months"}. Arrows compare{" "}
            {latest} with the month before.
          </CardDescription>
        </div>
      </CardHeader>
      <CardBody>
        {sorted.length === 0 ? (
          <p className="py-6 text-center text-sm text-muted">No spending was recorded in this period.</p>
        ) : (
          <ul className="flex flex-col gap-5">
            {sorted.map((c) => (
              <li key={c.categoryId}>
                <div className="flex items-baseline justify-between gap-3">
                  <span className="text-sm font-medium">{c.category}</span>
                  <Amount value={c.periodTotal} className="text-sm" />
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-paper" aria-hidden="true">
                  <div className="h-full rounded-full bg-pilot-500" style={{ width: `${(c.periodTotal / max) * 100}%` }} />
                </div>
                <div className="mt-1.5 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 text-xs text-muted">
                  <span>
                    {formatShare(c.periodShare)} of spending · about{" "}
                    <Amount value={c.monthlyAverage} className="text-xs text-ink-soft" /> a month
                  </span>
                  <span className="flex items-baseline gap-1.5">
                    {latest} <Amount value={c.amount} className="text-xs text-ink-soft" />
                    <Change ratio={c.changeVsLastMonth} />
                  </span>
                </div>
              </li>
            ))}
          </ul>
        )}
      </CardBody>
    </Card>
  );
}
