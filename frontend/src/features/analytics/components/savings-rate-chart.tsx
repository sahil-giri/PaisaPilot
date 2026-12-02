import { Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatINR, formatMonthShort } from "@/lib/format";
import type { MonthlyTrendPoint } from "@/types/analytics";
import { formatRate } from "../helpers";

/**
 * Share of income kept each month. Same construction as the dashboard's cashflow chart
 * (HTML/CSS columns, a hidden table for screen readers). Months where more was spent than
 * earned hang below a zero line in red, so a bad month is visible rather than clipped.
 * The rates come straight from the API; this component only scales them to the plot.
 */
export function SavingsRateChart({ points, className }: { points: MonthlyTrendPoint[]; className?: string }) {
  const rates = points.map((p) => p.savingsRate);
  const highest = Math.max(0, ...rates);
  const lowest = Math.min(0, ...rates);
  const step = highest - lowest > 0.6 ? 0.2 : 0.1;

  // Round up/down to a whole gridline; leave one spare step below zero so a loss label has room.
  const top = Math.max(step, Math.ceil(highest / step - 1e-9) * step);
  const bottom = lowest < 0 ? Math.floor(lowest / step + 1e-9) * step - step : 0;
  const range = top - bottom;
  const at = (rate: number) => ((rate - bottom) / range) * 100; // % from the bottom of the plot
  const zero = at(0);
  const ticks = Array.from({ length: Math.round(range / step) + 1 }, (_, i) => Math.round((bottom + i * step) * 100) / 100);

  return (
    <Card className={cn("flex flex-col", className)}>
      <CardHeader>
        <div>
          <CardTitle>Savings rate</CardTitle>
          <CardDescription>The share of your income you kept each month.</CardDescription>
        </div>
      </CardHeader>

      <CardBody className="flex flex-1 flex-col">
        <div aria-hidden="true" className="grid flex-1 grid-cols-[2.5rem_1fr] grid-rows-[1fr_auto] gap-x-2">
          {/* axis labels */}
          <div className="relative mt-5 min-h-52">
            {ticks.map((t) => (
              <span
                key={t}
                className="tabular absolute right-0 -translate-y-1/2 font-display text-xs text-muted"
                style={{ bottom: `${at(t)}%` }}
              >
                {formatRate(t)}
              </span>
            ))}
          </div>

          {/* plot area */}
          <div className="relative mt-5 min-h-52">
            {ticks.map((t) => (
              <div
                key={t}
                className={cn("absolute inset-x-0 border-t", t === 0 ? "border-line-strong" : "border-line")}
                style={{ bottom: `${at(t)}%` }}
              />
            ))}
            <div className="absolute inset-0 flex justify-between gap-2 sm:gap-4">
              {points.map((p) => {
                const gain = p.savingsRate >= 0;
                const edge = at(p.savingsRate);
                // The label uses an inline transform only: Tailwind v4 translate utilities are a separate
                // CSS property and would stack with it.
                return (
                  <div key={p.month} className="relative h-full flex-1">
                    <div
                      className={cn(
                        "absolute left-1/2 w-full max-w-8 -translate-x-1/2",
                        gain ? "rounded-t-[0.3rem] bg-gain-600" : "rounded-b-[0.3rem] bg-loss-600",
                      )}
                      style={{ bottom: `${gain ? zero : edge}%`, height: `${Math.abs(edge - zero)}%` }}
                    />
                    <span
                      className={cn(
                        "tabular absolute left-1/2 whitespace-nowrap font-display text-xs font-medium",
                        gain ? "pb-0.5 text-ink-soft" : "text-loss-600",
                      )}
                      style={{ bottom: `${edge}%`, transform: gain ? "translateX(-50%)" : "translate(-50%, 100%)" }}
                    >
                      {formatRate(p.savingsRate)}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>

          {/* month labels */}
          <span />
          <div className="mt-2 flex justify-between gap-2 sm:gap-4">
            {points.map((p) => (
              <span key={p.month} className="min-w-0 flex-1 text-center text-xs text-muted">
                {formatMonthShort(p.month)}
              </span>
            ))}
          </div>
        </div>

        <div className="sr-only">
          <table>
            <caption>Savings rate by month</caption>
            <thead>
              <tr>
                <th scope="col">Month</th>
                <th scope="col">Income</th>
                <th scope="col">Spent</th>
                <th scope="col">Saved</th>
                <th scope="col">Savings rate</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.month}>
                  <th scope="row">{formatMonthShort(p.month)}</th>
                  <td>{formatINR(p.income)}</td>
                  <td>{formatINR(p.expenses)}</td>
                  <td>{formatINR(p.netSavings)}</td>
                  <td>{formatRate(p.savingsRate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardBody>
    </Card>
  );
}
