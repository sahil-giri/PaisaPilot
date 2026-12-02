"use client";

import { useEffect } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { Button, ErrorState } from "@/components/ui";

/** Keeps the page header visible and says specifically what failed. `retry` re-renders the segment (Next.js 16). */
export default function TransactionsError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <>
      <PageHeader href="/transactions" />
      <ErrorState
        title="We couldn't load your transactions"
        description="Check your connection and try again. Your filters are kept in the address bar, so nothing is lost."
        action={<Button onClick={() => retry()}>Try again</Button>}
      />
    </>
  );
}
