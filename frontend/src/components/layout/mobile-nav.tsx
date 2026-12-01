"use client";

import { Menu, X } from "lucide-react";
import { useRef } from "react";
import { Brand } from "./brand";
import { SidebarContent } from "./sidebar";

/**
 * Top bar + slide-in drawer for screens below `lg`.
 * Uses the native <dialog> element, which gives us focus trapping, Escape to
 * close and an inert page behind it without extra dependencies.
 */
export function MobileNav() {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const close = () => dialogRef.current?.close();

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-surface/95 px-4 backdrop-blur lg:hidden">
      <Brand />
      <button
        type="button"
        onClick={() => dialogRef.current?.showModal()}
        aria-label="Open menu"
        className="grid size-10 place-items-center rounded-control text-ink hover:bg-pilot-50"
      >
        <Menu className="size-5" aria-hidden="true" />
      </button>

      <dialog
        ref={dialogRef}
        aria-label="Menu"
        // Clicking the backdrop targets the <dialog> itself (its content fills the panel).
        onClick={(e) => e.target === e.currentTarget && close()}
        className="m-0 h-dvh max-h-none w-72 max-w-[85vw] bg-ink p-0 text-white backdrop:bg-ink/50"
      >
        <div className="relative h-full">
          <SidebarContent onNavigate={close} />
          <button
            type="button"
            onClick={close}
            aria-label="Close menu"
            className="absolute right-3 top-6 grid size-8 place-items-center rounded-control text-white/72 hover:bg-white/10 hover:text-white focus-visible:outline-marigold-500"
          >
            <X className="size-5" aria-hidden="true" />
          </button>
        </div>
      </dialog>
    </header>
  );
}
