"use client";

import { useEffect } from "react";
import { Button, ErrorState } from "@/components/ui";

/** Catches failures from any page in the app shell. Next.js passes `retry` to re-render the segment. */
export default function AppError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <ErrorState
      title="We couldn't load this page"
      description="Check your connection and try again. If it keeps happening, the PaisaPilot service may be down."
      action={<Button onClick={() => retry()}>Try again</Button>}
    />
  );
}
