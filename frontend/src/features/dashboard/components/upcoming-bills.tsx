import { Amount, Badge, type BadgeTone, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatDayMonth, formatINR } from "@/lib/format";
import type { BillStatus, UpcomingBill } from "@/types/finance";

const statusMeta: Record<BillStatus, { label: string; tone: BadgeTone }> = {
  overdue: { label: "Overdue", tone: "negative" },
  due_soon: { label: "Due soon", tone: "warning" },
  scheduled: { label: "Scheduled", tone: "neutral" },
};

export function UpcomingBills({ bills, className }: { bills: UpcomingBill[]; className?: string }) {
  const total = bills.reduce((sum, b) => sum + b.amount, 0);

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Coming up</CardTitle>
          <CardDescription>
            {bills.length} payments totalling {formatINR(total)}
          </CardDescription>
        </div>
      </CardHeader>
      <CardBody>
        <ul className="divide-y divide-line">
          {bills.map((b) => {
            const { label, tone } = statusMeta[b.status];
            return (
              <li key={b.id} className="flex items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{b.name}</p>
                  <p className="mt-0.5 flex items-center gap-2 text-xs text-muted">
                    {formatDayMonth(b.dueDate)}
                    <Badge tone={tone}>{label}</Badge>
                  </p>
                </div>
                <Amount value={b.amount} className="shrink-0 text-sm" />
              </li>
            );
          })}
        </ul>
      </CardBody>
    </Card>
  );
}
