import { PrivateLink } from "@/components/layout/private-link";
import { cn } from "@/lib/cn";

export function Brand({ className }: { className?: string }) {
  return (
    <PrivateLink
      href="/dashboard"
      className={cn("flex items-center gap-2.5 rounded-control focus-visible:outline-marigold-500", className)}
    >
      <span
        aria-hidden="true"
        className="grid size-8 place-items-center rounded-[0.55rem] bg-marigold-500 font-display text-lg font-bold text-ink"
      >
        ₹
      </span>
      <span className="font-display text-lg font-semibold tracking-tight">PaisaPilot</span>
    </PrivateLink>
  );
}
