import type { ReactNode } from "react";
import { MobileNav } from "./mobile-nav";
import { SidebarContent } from "./sidebar";

/**
 * Responsive application frame.
 *  - lg and up: fixed 16.5rem sidebar + scrolling content column
 *  - below lg:  sticky top bar with a drawer menu
 */
export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16.5rem_minmax(0,1fr)]">
      <a
        href="#main"
        className="sr-only z-50 rounded-control bg-surface px-4 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        Skip to content
      </a>

      <aside className="hidden lg:block">
        <div className="sticky top-0 h-dvh">
          <SidebarContent />
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        <MobileNav />
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 lg:px-10 lg:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}
