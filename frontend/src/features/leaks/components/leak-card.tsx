import { ChevronDown, Lightbulb } from "lucide-react";
import Link from "next/link";
import { Amount, Badge, buttonStyles, Card, CardBody, CardDescription, CardTitle } from "@/components/ui";
import { formatFullDate, formatPercent } from "@/lib/format";
import type { LeakDetail } from "@/types/leaks";
import { transactionsHref } from "@/features/transactions/filters";
import { leakKindMeta, leakSeverityMeta } from "../kinds";

/**
 * One detected leak. The headline (what, how much) is always visible; the working
 * (how it was estimated, which transactions) sits in a native <details>, which is
 * keyboard accessible and needs no client JavaScript.
 */
export function LeakCard({ leak, totalMonthlyLoss }: { leak: LeakDetail; totalMonthlyLoss: number }) {
  const { label: kindLabel, icon: Icon } = leakKindMeta(leak.kind);
  const severity = leakSeverityMeta(leak.severity);
  const share = totalMonthlyLoss > 0 ? leak.estimatedMonthlyLoss / totalMonthlyLoss : 0;

  return (
    <Card as="article">
      <CardBody className="flex flex-col gap-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
          <div className="flex min-w-0 gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-full bg-loss-100 text-loss-600">
              <Icon className="size-5" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <CardTitle as="h3">{leak.title}</CardTitle>
              <div className="mt-2 flex flex-wrap gap-2">
                <Badge tone="info">{kindLabel}</Badge>
                <Badge tone={severity.tone}>{severity.label}</Badge>
              </div>
            </div>
          </div>
          <div className="sm:shrink-0 sm:text-right">
            <p>
              <Amount value={leak.estimatedMonthlyLoss} className="text-2xl text-loss-600" />
              <span className="text-sm text-muted"> /month</span>
            </p>
            <p className="text-sm text-muted">
              about <Amount value={leak.estimatedAnnualLoss} className="text-sm text-ink" /> a year
            </p>
          </div>
        </div>

        <CardDescription className="mt-0 text-base text-ink-soft">{leak.description}</CardDescription>

        <div>
          <div className="h-1.5 overflow-hidden rounded-full bg-paper" aria-hidden="true">
            <div className="h-full rounded-full bg-loss-600" style={{ width: `${Math.max(share * 100, 3)}%` }} />
          </div>
          <p className="mt-1.5 text-xs text-muted">{formatPercent(share)} of everything leaking</p>
        </div>

        <p className="flex gap-2 rounded-tile bg-pilot-50 px-4 py-3 text-sm text-ink-soft">
          <Lightbulb className="mt-0.5 size-4 shrink-0 text-pilot-600" aria-hidden="true" />
          <span>
            <span className="font-medium text-ink">What you could do: </span>
            {leak.suggestion}
          </span>
        </p>

        <details className="group rounded-tile border border-line bg-paper">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
            How we worked this out
            <ChevronDown className="size-4 text-muted transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <div className="border-t border-line px-4 py-3">
            <p className="text-sm text-ink-soft">{leak.basis}</p>
            {leak.evidence.length > 0 && (
              <>
                <h4 className="mt-4 text-xs font-medium text-muted">Transactions behind this</h4>
                <ul className="mt-1 divide-y divide-line">
                  {leak.evidence.map((e) => (
                    <li key={e.transactionId} className="flex items-start justify-between gap-3 py-2 text-sm">
                      <span className="min-w-0">
                        <span className="block font-medium">{e.description}</span>
                        <span className="tabular text-xs text-muted">{formatFullDate(e.date)}</span>
                      </span>
                      <Amount value={e.amount} className="shrink-0" />
                    </li>
                  ))}
                </ul>
                {leak.occurrences > leak.evidence.length && (
                  <p className="mt-2 text-xs text-muted">
                    Showing the latest {leak.evidence.length} of {leak.occurrences} transactions.
                  </p>
                )}
              </>
            )}
            {leak.categoryId && (
              <Link
                href={transactionsHref({ categoryId: leak.categoryId })}
                className={buttonStyles({ variant: "secondary", size: "sm", className: "mt-4" })}
              >
                See these in Transactions
              </Link>
            )}
          </div>
        </details>
      </CardBody>
    </Card>
  );
}
