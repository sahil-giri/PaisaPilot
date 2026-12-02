import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { Amount, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatPercent } from "@/lib/format";
import type { CategorySpend } from "@/types/finance";

function Change({ ratio }: { ratio: number | null }) {
  if (ratio === null) return <span className="text-xs text-muted">No comparison</span>;
  if (Math.abs(ratio) < 0.01) return <span className="text-xs text-muted">No change</span>;
  const up = ratio > 0;
  const Icon = up ? ArrowUpRight : ArrowDownRight;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 text-xs font-medium",
        up ? (ratio >= 0.1 ? "text-marigold-700" : "text-muted") : "text-gain-600",
      )}
    >
      <Icon className="size-3.5" aria-hidden="true" />
      {formatPercent(Math.abs(ratio))}
      <span className="sr-only">{up ? " more" : " less"} than last month</span>
    </span>
  );
}

export function SpendingBreakdown({ categories, className }: { categories: CategorySpend[]; className?: string }) {
  const sorted = [...categories].sort((a, b) => Number(b.amount) - Number(a.amount));
  const max = Number(sorted[0]?.amount) || 1;

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Where your money went</CardTitle>
          <CardDescription>This month, by category, compared with last month.</CardDescription>
        </div>
      </CardHeader>
      <CardBody>
        {!sorted.length && <p className="text-sm text-muted">No spending recorded this month.</p>}
        <ul className="flex flex-col gap-4">
          {sorted.map((c) => (
            <li key={c.categoryId ?? "uncategorised"}>
              <div className="flex items-baseline justify-between gap-3">
                <span className="text-sm font-medium">{c.category}</span>
                <span className="flex items-baseline gap-3">
                  <Change ratio={c.changeVsLastMonth} />
                  <Amount value={c.amount} className="text-sm" />
                </span>
              </div>
              <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-paper" aria-hidden="true">
                <div className="h-full rounded-full bg-pilot-500" style={{ width: `${(Number(c.amount) / max) * 100}%` }} />
              </div>
              <p className="sr-only">{formatPercent(c.share)} of spending this month</p>
            </li>
          ))}
        </ul>
      </CardBody>
    </Card>
  );
}
