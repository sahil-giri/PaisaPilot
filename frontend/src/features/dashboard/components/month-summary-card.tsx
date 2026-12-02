import { Amount, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatMonthYear, formatPercent } from "@/lib/format";
import type { MonthSummary, Rupees } from "@/types/finance";

export function MonthSummaryCard({ summary, surplus, className }: { summary: MonthSummary; surplus: Rupees; className?: string }) {
  const rows = [
    { label: "Income", value: summary.income },
    { label: "Spent", value: summary.expenses },
    { label: "Invested", value: summary.investments },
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
            <dt className="text-sm text-muted">Surplus before investments</dt>
            <dd className="text-right">
              <Amount value={surplus} className={Number(surplus) < 0 ? "text-2xl text-loss-600" : "text-2xl text-gain-600"} />
              {summary.savingsRate !== null && <p className="text-xs text-muted">{formatPercent(summary.savingsRate)} of your income</p>}
            </dd>
          </div>
        </dl>
      </CardBody>
    </Card>
  );
}
