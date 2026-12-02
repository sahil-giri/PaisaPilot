import { Amount, Card, CardBody } from "@/components/ui";
import type { LeakReport } from "@/types/leaks";

/** Headline totals for every leak found. */
export function LeaksSummary({ report, className }: { report: LeakReport; className?: string }) {
  return (
    <Card as="div" className={className}>
      <CardBody className="py-4">
        <dl className="grid grid-cols-3 gap-4">
          <div>
            <dt className="text-xs text-muted sm:text-sm">Lost each month</dt>
            <dd>
              <Amount value={report.totalMonthlyLoss} className="text-base text-loss-600 sm:text-xl" />
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted sm:text-sm">Lost each year</dt>
            <dd>
              <Amount value={report.totalAnnualLoss} className="text-base text-loss-600 sm:text-xl" />
            </dd>
          </div>
          <div>
            <dt className="text-xs text-muted sm:text-sm">Leaks found</dt>
            <dd className="tabular font-display text-base font-semibold sm:text-xl">{report.leaks.length}</dd>
          </div>
        </dl>
      </CardBody>
    </Card>
  );
}
