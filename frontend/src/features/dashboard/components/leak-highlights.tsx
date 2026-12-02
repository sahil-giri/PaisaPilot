import { PrivateLink } from "@/components/layout/private-link";
import { Amount, buttonStyles, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatINR } from "@/lib/format";
import type { MoneyLeak, Rupees } from "@/types/finance";

export function LeakHighlights({ leaks, total, className }: { leaks: MoneyLeak[]; total: Rupees | null; className?: string }) {
  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Money leaks</CardTitle>
          <CardDescription>
            {total === null ? "More transaction history is needed to check for leaks."
              : leaks.length ? `${formatINR(total)} in actual costs this month.`
              : "No money leaks found this month."}
          </CardDescription>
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
                  <span className="text-xs text-muted">{l.basis === "possible_duplicate_charge" ? " possible charge" : " /mo"}</span>
                </p>
              </div>
              <p className="mt-0.5 text-xs text-muted">{l.description}</p>
            </li>
          ))}
        </ul>
        <PrivateLink href="/leaks" className={buttonStyles({ variant: "secondary", size: "sm", className: "self-start" })}>
          Review all leaks
        </PrivateLink>
      </CardBody>
    </Card>
  );
}
