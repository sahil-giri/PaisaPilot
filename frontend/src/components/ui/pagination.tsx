import { ChevronLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import { buttonStyles } from "./button";
import { cn } from "@/lib/cn";

/**
 * Previous / Next links. Plain links (no client state), so pagination works
 * from the URL: shareable, back-button friendly and refresh safe.
 * `hrefFor(page)` returns the URL for a given 1-based page.
 */
export function Pagination({
  page,
  totalPages,
  hrefFor,
  className,
}: {
  page: number;
  totalPages: number;
  hrefFor: (page: number) => string;
  className?: string;
}) {
  if (totalPages <= 1) return null;
  const hasPrev = page > 1;
  const hasNext = page < totalPages;
  const styles = buttonStyles({ variant: "secondary", size: "sm" });

  return (
    <nav aria-label="Pagination" className={cn("flex items-center gap-3", className)}>
      {hasPrev ? (
        <Link href={hrefFor(page - 1)} rel="prev" className={styles}>
          <ChevronLeft className="size-4" aria-hidden="true" />
          Previous
        </Link>
      ) : (
        <span aria-disabled="true" className={styles}>
          <ChevronLeft className="size-4" aria-hidden="true" />
          Previous
        </span>
      )}
      <span className="tabular text-sm text-muted" aria-live="polite">
        Page {page} of {totalPages}
      </span>
      {hasNext ? (
        <Link href={hrefFor(page + 1)} rel="next" className={styles}>
          Next
          <ChevronRight className="size-4" aria-hidden="true" />
        </Link>
      ) : (
        <span aria-disabled="true" className={styles}>
          Next
          <ChevronRight className="size-4" aria-hidden="true" />
        </span>
      )}
    </nav>
  );
}
