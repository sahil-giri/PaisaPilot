import { Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatINR, formatMonthShort } from "@/lib/format";
import type { CashflowPoint } from "@/types/finance";

const STEP = 50_000;

/**
 * Income vs spending, last six months. Built with HTML/CSS (not SVG) so labels
 * keep their real size on small screens. A visually hidden table carries the
 * same data for screen readers.
 */
export function CashflowChart({ points, className }: { points: CashflowPoint[]; className?: string }) {
  const peak = Math.max(...points.flatMap((p) => [p.income, p.expenses]), 1);
  const top = Math.ceil(peak / STEP) * STEP;
  const ticks = Array.from({ length: top / STEP + 1 }, (_, i) => i * STEP);
  const heightPct = (v: number) => `${(v / top) * 100}%`;

  return (
    <Card className={cn("flex flex-col", className)}>
      <CardHeader>
        <div>
          <CardTitle>Income and spending</CardTitle>
          <CardDescription>
            Last {points.length} {points.length === 1 ? "month" : "months"}
          </CardDescription>
        </div>
        <ul className="flex gap-4 text-xs text-ink-soft" aria-hidden="true">
          <li className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-[3px] bg-pilot-600" /> Income
          </li>
          <li className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-[3px] bg-marigold-500" /> Spent
          </li>
        </ul>
      </CardHeader>

      <CardBody className="flex flex-1 flex-col">
        <div aria-hidden="true" className="grid flex-1 grid-cols-[3rem_1fr] grid-rows-[1fr_auto] gap-x-2">
          {/* plot area */}
          <div className="relative min-h-52">
            {ticks.map((t) => (
              <span
                key={t}
                className="tabular absolute right-0 -translate-y-1/2 font-display text-xs text-muted"
                style={{ bottom: heightPct(t) }}
              >
                {t === 0 ? "0" : formatINR(t, { compact: true })}
              </span>
            ))}
          </div>
          <div className="relative min-h-52">
            {ticks.map((t) => (
              <div key={t} className="absolute inset-x-0 border-t border-line" style={{ bottom: heightPct(t) }} />
            ))}
            <div className="absolute inset-0 flex items-end justify-between gap-2 sm:gap-4">
              {points.map((p) => (
                <div key={p.month} className="flex h-full flex-1 items-end justify-center gap-1">
                  <div className="w-full max-w-6 rounded-t-[0.3rem] bg-pilot-600" style={{ height: heightPct(p.income) }} />
                  <div className="w-full max-w-6 rounded-t-[0.3rem] bg-marigold-500" style={{ height: heightPct(p.expenses) }} />
                </div>
              ))}
            </div>
          </div>

          {/* month labels */}
          <span />
          <div className="mt-2 flex justify-between gap-2 sm:gap-4">
            {points.map((p) => (
              <span key={p.month} className="flex-1 text-center text-xs text-muted">
                {formatMonthShort(p.month)}
              </span>
            ))}
          </div>
        </div>

        <div className="sr-only">
          <table>
            <caption>Income and spending by month</caption>
            <thead>
              <tr>
                <th scope="col">Month</th>
                <th scope="col">Income</th>
                <th scope="col">Spent</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.month}>
                  <th scope="row">{formatMonthShort(p.month)}</th>
                  <td>{formatINR(p.income)}</td>
                  <td>{formatINR(p.expenses)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardBody>
    </Card>
  );
}
