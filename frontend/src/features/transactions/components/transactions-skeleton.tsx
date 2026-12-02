import { Card, CardBody, Skeleton } from "@/components/ui";

/** Matches the Transactions layout (filters, totals, list) so the page doesn't jump when data arrives. */
export function TransactionsSkeleton() {
  return (
    <div role="status" aria-label="Loading your transactions" className="flex flex-col gap-5">
      <Card as="div">
        <CardBody className="grid gap-4 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1.3fr_1fr_1fr]">
          {Array.from({ length: 5 }, (_, i) => (
            <div key={i} className="space-y-2">
              <Skeleton className="h-4 w-16" />
              <Skeleton className="h-10 w-full" />
            </div>
          ))}
        </CardBody>
      </Card>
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
      <Card as="div">
        <CardBody className="space-y-4">
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-9 w-full" />
          ))}
        </CardBody>
      </Card>
      <span className="sr-only">Loading…</span>
    </div>
  );
}
