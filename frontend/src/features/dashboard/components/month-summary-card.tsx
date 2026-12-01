import { Amount, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatMonthYear, formatPercent } from "@/lib/format";
import type { MonthSummary } from "@/types/finance";

export function MonthSummaryCard({ summary, className }: { summary: MonthSummary; className?: string }) {
  const saved = summary.income - summary.expenses;
  const rows = [
    { label: "Income", value: summary.income },
    { label: "Spent", value: summary.expenses },
  ];

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>This month</CardTitle>
          <CardDescription>{formatMonthYear(`${summary.month}-01`)}</CardDescription>
        </div>
      </CardHeader>
      <CardBody>
        <dl className="divide-y divide-line">
          {rows.map((r) => (
            <div key={r.label} className="flex items-baseline justify-between py-3 first:pt-0">
              <dt className="text-sm text-muted">{r.label}</dt>
              <dd>
                <Amount value={r.value} className="text-xl" />
              </dd>
            </div>
          ))}
          <div className="flex items-baseline justify-between pt-3">
            <dt className="text-sm text-muted">Saved</dt>
            <dd className="text-right">
              <Amount value={saved} className="text-2xl text-gain-600" />
              <p className="text-xs text-muted">{formatPercent(summary.savingsRate)} of your income</p>
            </dd>
          </div>
        </dl>
      </CardBody>
    </Card>
  );
}
