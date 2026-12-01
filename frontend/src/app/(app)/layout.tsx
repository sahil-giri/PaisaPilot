import type { ReactNode } from "react";
import { AppShell } from "@/components/layout/app-shell";

/**
 * Route group: every page inside (app) gets the sidebar shell.
 * Auth, when added, hooks in here without touching individual pages.
 */
export default function AppLayout({ children }: { children: ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
