import { Amount, Card, CardBody } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { TransactionSummary as Summary } from "@/types/transactions";

/** Totals for everything that matches the filters (all pages), as returned by the API. */
export function TransactionSummary({ summary, className }: { summary: Summary; className?: string }) {
  const net = summary.totalIncome - summary.totalExpenses;
  const stats = [
    { label: "Money in", value: summary.totalIncome, tone: "text-gain-600" },
    { label: "Money out", value: summary.totalExpenses, tone: "text-ink" },
    { label: net >= 0 ? "Net saved" : "Net overspent", value: Math.abs(net), tone: net >= 0 ? "text-gain-600" : "text-loss-600" },
  ];

  return (
    <Card as="div" className={className}>
      <CardBody className="py-4">
        <dl className="grid grid-cols-3 gap-4">
          {stats.map((s) => (
            <div key={s.label}>
              <dt className="text-xs text-muted sm:text-sm">{s.label}</dt>
              <dd>
                <Amount value={s.value} className={cn("text-base sm:text-xl", s.tone)} />
              </dd>
            </div>
          ))}
        </dl>
      </CardBody>
    </Card>
  );
}
