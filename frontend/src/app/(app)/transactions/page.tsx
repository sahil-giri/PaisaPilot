import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/layout/page-header";
import type { SearchParams } from "@/features/transactions/filters";
import { TransactionsContent } from "@/features/transactions/components/transactions-content";
import { TransactionsSkeleton } from "@/features/transactions/components/transactions-skeleton";

export const metadata: Metadata = { title: "Transactions" };

/**
 * `searchParams` is a Promise and is awaited INSIDE <Suspense> (in
 * TransactionsContent), so the header and skeleton stream first.
 */
export default function TransactionsPage({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return (
    <>
      <PageHeader href="/transactions" />
      <Suspense fallback={<TransactionsSkeleton />}>
        <TransactionsContent searchParams={searchParams} />
      </Suspense>
    </>
  );
}
