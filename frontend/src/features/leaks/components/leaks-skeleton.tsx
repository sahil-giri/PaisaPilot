import { Card, CardBody, Skeleton } from "@/components/ui";

/** Matches the Money Leaks layout (totals, then cards) so the page doesn't jump when data arrives. */
export function LeaksSkeleton() {
  return (
    <div role="status" aria-label="Loading your money leaks" className="flex flex-col gap-5">
      <Card as="div">
        <CardBody className="grid grid-cols-3 gap-4 py-4">
          {Array.from({ length: 3 }, (_, i) => (
            <div key={i} className="space-y-2">
              <Skeleton className="h-4 w-16" />
              <Skeleton className="h-7 w-24" />
            </div>
          ))}
        </CardBody>
      </Card>
      {Array.from({ length: 3 }, (_, i) => (
        <Card as="div" key={i}>
          <CardBody className="space-y-4">
            <div className="flex items-start gap-3">
              <Skeleton className="size-10 shrink-0 rounded-full" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-5 w-3/5" />
                <Skeleton className="h-5 w-32" />
              </div>
              <Skeleton className="h-8 w-24" />
            </div>
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-12 w-full" />
          </CardBody>
        </Card>
      ))}
      <span className="sr-only">Loading…</span>
    </div>
  );
}
