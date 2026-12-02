import { Card, CardBody, Skeleton } from "@/components/ui";

/** Matches the dashboard grid so the page doesn't jump when data arrives. */
export function DashboardSkeleton() {
  return (
    <div role="status" aria-label="Loading your dashboard" className="grid grid-cols-1 gap-5 lg:grid-cols-3">
      <Card as="div" className="lg:col-span-2">
        <CardBody className="space-y-6">
          <Skeleton className="h-6 w-40" />
          <div className="grid gap-8 md:grid-cols-[auto_1fr]">
            <Skeleton className="mx-auto h-48 w-64 rounded-full" />
            <div className="space-y-5">
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} className="h-8 w-full" />
              ))}
            </div>
          </div>
        </CardBody>
      </Card>
      {Array.from({ length: 5 }, (_, i) => (
        <Card as="div" key={i}>
          <CardBody className="space-y-4">
            <Skeleton className="h-6 w-32" />
            <Skeleton className="h-32 w-full" />
          </CardBody>
        </Card>
      ))}
      <span className="sr-only">Loading…</span>
    </div>
  );
}
