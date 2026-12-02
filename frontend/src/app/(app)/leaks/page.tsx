import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { LeaksContent } from "@/features/leaks/components/leaks-content";
import { LeaksSkeleton } from "@/features/leaks/components/leaks-skeleton";

export const metadata: Metadata = { title: "Money leaks" };

export default function LeaksPage() {
  return (
    <>
      <PageHeader href="/leaks" />
      <Suspense fallback={<LeaksSkeleton />}>
        <LeaksContent />
      </Suspense>
    </>
  );
}
