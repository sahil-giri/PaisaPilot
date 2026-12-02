import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { Badge, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { cn } from "@/lib/cn";
import type { HealthScore } from "@/types/finance";
import { bandMeta, factorBarClass } from "../health";
import { HealthScoreDial } from "./health-score-dial";

export function HealthScoreCard({ health, className }: { health: HealthScore; className?: string }) {
  const { label, tone } = bandMeta[health.band];
  const change = health.changeFromLastMonth ?? 0;
  const ChangeIcon = change > 0 ? ArrowUpRight : change < 0 ? ArrowDownRight : Minus;
  // Weakest factors first: that is where the person can act.
  const factors = [...health.factors].sort((a, b) => a.score - b.score);

  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Financial health</CardTitle>
          <CardDescription>How resilient your money is right now.</CardDescription>
        </div>
        <Badge tone={tone}>{label}</Badge>
      </CardHeader>

      <CardBody className="grid gap-8 md:grid-cols-[auto_1fr] md:items-center">
        <div className="flex flex-col items-center gap-1">
          <HealthScoreDial score={health.score} bandLabel={label} />
          {health.changeFromLastMonth !== null && <p
            className={cn(
              "flex items-center gap-1 text-sm font-medium",
              change > 0 ? "text-gain-600" : change < 0 ? "text-loss-600" : "text-muted",
            )}
          >
            <ChangeIcon className="size-4" aria-hidden="true" />
            {change === 0
              ? "No change since last month"
              : `${Math.abs(change)} ${Math.abs(change) === 1 ? "point" : "points"} ${change > 0 ? "up" : "down"} since last month`}
          </p>}
        </div>

        <div>
          <h3 className="font-display text-base font-semibold">What shapes your score</h3>
          <ul className="mt-3 flex flex-col gap-4">
            {factors.map((f) => (
              <li key={f.id}>
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="font-medium">{f.label}</span>
                  <span className="tabular font-display font-semibold">{f.score}</span>
                </div>
                <div
                  role="meter"
                  aria-label={f.label}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={f.score}
                  className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line"
                >
                  <div className={cn("h-full rounded-full", factorBarClass(f.score))} style={{ width: `${f.score}%` }} />
                </div>
                <p className="mt-1 text-xs text-muted">{f.note}</p>
              </li>
            ))}
          </ul>
        </div>
      </CardBody>
    </Card>
  );
}
