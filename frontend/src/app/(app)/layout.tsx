import { Suspense, type ReactNode } from "react";
import { AppShell } from "@/components/layout/app-shell";
import { SessionBoundary } from "@/components/layout/session-boundary";
import { ErrorState } from "@/components/ui";
import { ApiError, apiFetch } from "@/lib/api/client";
import { sessionExpiry } from "@/lib/auth/session";
import type { User } from "@/types/finance";

async function PrivateLayout({ children }: { children: ReactNode }) {
  try {
    await apiFetch<User>("/auth/me");
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    return (
      <main className="mx-auto max-w-xl px-4 py-10">
        <ErrorState title="Could not verify your session" description="Reload the page to try again." />
      </main>
    );
  }
  return (
    <SessionBoundary expiresAt={await sessionExpiry()}>
      <AppShell>{children}</AppShell>
    </SessionBoundary>
  );
}

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<p role="status" className="p-6">Checking your session…</p>}>
      <PrivateLayout>{children}</PrivateLayout>
    </Suspense>
  );
}
