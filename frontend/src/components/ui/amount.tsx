import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type { Rupees } from "@/types/finance";

/**
 * The one way to render money. Uses the display face (which has a real ₹
 * glyph and tabular figures) so columns of amounts line up.
 */
export function Amount({
  value,
  compact,
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { value: Rupees; compact?: boolean }) {
  return (
    <span className={cn("tabular font-display font-semibold", className)} {...props}>
      {formatINR(value, { compact })}
    </span>
  );
}
