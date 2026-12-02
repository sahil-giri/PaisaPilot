import { ReceiptIndianRupee, SearchX } from "lucide-react";
import Link from "next/link";
import { buttonStyles, Card, EmptyState, Pagination } from "@/components/ui";
import { categoriesService } from "@/services/categories";
import { transactionsService } from "@/services/transactions";
import { hasActiveFilters, parseTransactionFilters, transactionsHref, type SearchParams } from "../filters";
import { TransactionFilters } from "./transaction-filters";
import { TransactionSummary } from "./transaction-summary";
import { TransactionsTable } from "./transactions-table";

/**
 * Async server component: the only place the Transactions page touches data,
 * and it does so through the services. It reads the URL's search params, so the
 * page wraps it in <Suspense> (required by Cache Components).
 */
export async function TransactionsContent({ searchParams }: { searchParams: Promise<SearchParams> }) {
  const query = parseTransactionFilters(await searchParams);
  const [categories, list] = await Promise.all([categoriesService.list(), transactionsService.list(query)]);

  const filtered = hasActiveFilters(query);
  const page = query.page ?? 1;

  // Nothing at all, and no filters to blame: a true first-run state.
  if (list.totalItems === 0 && !filtered) {
    return (
      <EmptyState
        icon={ReceiptIndianRupee}
        title="No transactions yet"
        description="Once your accounts are connected, every payment and deposit will show up here."
      />
    );
  }

  const first = (list.page - 1) * list.pageSize + 1;
  const last = first + list.items.length - 1;

  return (
    <div className="flex flex-col gap-5">
      <TransactionFilters query={query} categories={categories} />

      {list.totalItems === 0 ? (
        <EmptyState
          icon={SearchX}
          title="No transactions match these filters"
          description="Try a different search, widen the dates, or clear the filters to see everything."
          action={
            <Link href="/transactions" className={buttonStyles({ variant: "secondary" })}>
              Clear filters
            </Link>
          }
        />
      ) : (
        <>
          <TransactionSummary summary={list.summary} />

          <Card as="div" className="overflow-hidden">
            {list.items.length === 0 ? (
              // A page number beyond the end (e.g. an old bookmark).
              <div className="px-6 py-12 text-center">
                <p className="font-display text-lg font-semibold">That page is past the end</p>
                <p className="mt-1 text-sm text-muted">
                  There are {list.totalItems} matching transactions across {list.totalPages}{" "}
                  {list.totalPages === 1 ? "page" : "pages"}.
                </p>
                <Link
                  href={transactionsHref(query, list.totalPages)}
                  className={buttonStyles({ variant: "secondary", className: "mt-5" })}
                >
                  Go to the last page
                </Link>
              </div>
            ) : (
              <TransactionsTable transactions={list.items} categories={categories} />
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
              <p className="tabular text-sm text-muted">
                {list.items.length > 0
                  ? `Showing ${first}–${last} of ${list.totalItems} transactions`
                  : `${list.totalItems} transactions`}
              </p>
              <Pagination
                page={page}
                totalPages={list.totalPages}
                hrefFor={(p) => transactionsHref(query, p)}
              />
            </div>
          </Card>
        </>
      )}
    </div>
  );
}
