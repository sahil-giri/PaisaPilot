import { Card, CardBody, Skeleton } from "@/components/ui";

/** Matches the Analytics grid (summary cards, two charts, category list, table) so the page doesn't jump when data arrives. */
export function AnalyticsSkeleton() {
  return (
    <div role="status" aria-label="Loading your analytics" className="grid grid-cols-1 gap-5 lg:grid-cols-3">
      <div className="grid grid-cols-2 gap-4 lg:col-span-3 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Card as="div" key={i}>
            <CardBody className="space-y-3 p-4">
              <Skeleton className="h-4 w-20" />
              <Skeleton className="h-7 w-28" />
              <Skeleton className="h-3 w-24" />
            </CardBody>
          </Card>
        ))}
      </div>
      <Card as="div" className="lg:col-span-2">
        <CardBody className="space-y-4">
          <Skeleton className="h-6 w-40" />
          <Skeleton className="h-52 w-full" />
        </CardBody>
      </Card>
      <Card as="div">
        <CardBody className="space-y-4">
          <Skeleton className="h-6 w-32" />
          <Skeleton className="h-52 w-full" />
        </CardBody>
      </Card>
      <Card as="div" className="lg:col-span-2">
        <CardBody className="space-y-5">
          <Skeleton className="h-6 w-44" />
          {Array.from({ length: 5 }, (_, i) => (
            <Skeleton key={i} className="h-8 w-full" />
          ))}
        </CardBody>
      </Card>
      <Card as="div">
        <CardBody className="space-y-4">
          <Skeleton className="h-6 w-32" />
          <Skeleton className="h-24 w-full" />
        </CardBody>
      </Card>
      <Card as="div" className="lg:col-span-3">
        <CardBody className="space-y-4">
          <Skeleton className="h-6 w-36" />
          <Skeleton className="h-40 w-full" />
        </CardBody>
      </Card>
      <span className="sr-only">Loading…</span>
    </div>
  );
}
