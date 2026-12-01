import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

/** Loading placeholder. Decorative, so hidden from assistive tech. */
export function Skeleton({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div aria-hidden="true" className={cn("animate-pulse rounded-tile bg-line/70", className)} {...props} />
  );
}
