import Link from "next/link";
import { Amount, buttonStyles, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatINR } from "@/lib/format";
import type { MoneyLeak } from "@/types/finance";

export function LeakHighlights({ leaks, className }: { leaks: MoneyLeak[]; className?: string }) {
  const monthly = leaks.reduce((sum, l) => sum + l.estimatedMonthlyLoss, 0);

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Money leaks</CardTitle>
          <CardDescription>The biggest ones cost about {formatINR(monthly * 12)} a year.</CardDescription>
        </div>
      </CardHeader>
      <CardBody className="flex flex-col gap-4">
        <ul className="divide-y divide-line">
          {leaks.map((l) => (
            <li key={l.id} className="py-3 first:pt-0 last:pb-0">
              <div className="flex items-start justify-between gap-3">
                <p className="text-sm font-medium">{l.title}</p>
                <p className="shrink-0 text-right">
                  <Amount value={l.estimatedMonthlyLoss} className="text-sm text-loss-600" />
                  <span className="text-xs text-muted"> /mo</span>
                </p>
              </div>
              <p className="mt-0.5 text-xs text-muted">{l.description}</p>
            </li>
          ))}
        </ul>
        <Link href="/leaks" className={buttonStyles({ variant: "secondary", size: "sm", className: "self-start" })}>
          Review all leaks
        </Link>
      </CardBody>
    </Card>
  );
}
