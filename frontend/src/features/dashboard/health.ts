import type { BadgeTone } from "@/components/ui";
import type { HealthBand } from "@/types/finance";

export const bandMeta: Record<HealthBand, { label: string; tone: BadgeTone }> = {
  critical: { label: "Needs attention", tone: "negative" },
  fragile: { label: "Fragile", tone: "warning" },
  steady: { label: "Steady", tone: "info" },
  strong: { label: "Strong", tone: "positive" },
};

/** Bar colour for a 0–100 factor score. The number is always shown too, so colour is never the only signal. */
export function factorBarClass(score: number) {
  if (score >= 70) return "bg-gain-600";
  if (score >= 50) return "bg-marigold-500";
  return "bg-loss-600";
}
