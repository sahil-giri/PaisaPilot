import { Clock, Copy, Droplets, Percent, Receipt, Repeat, TrendingUp, type LucideIcon } from "lucide-react";
import type { BadgeTone } from "@/components/ui";
import type { LeakKind } from "@/types/finance";
import type { LeakSeverity } from "@/types/leaks";

/** Display names and icons for each leak kind. Unknown kinds from a newer backend fall back to "other". */
const kinds: Record<LeakKind, { label: string; icon: LucideIcon }> = {
  subscription: { label: "Subscription", icon: Repeat },
  fees: { label: "Fees", icon: Receipt },
  interest: { label: "Interest", icon: Percent },
  duplicate: { label: "Duplicate", icon: Copy },
  habit: { label: "Habit", icon: Clock },
  spike: { label: "Spending spike", icon: TrendingUp },
  other: { label: "Other", icon: Droplets },
};

export function leakKindMeta(kind: LeakKind) {
  return kinds[kind] ?? kinds.other;
}

const severities: Record<LeakSeverity, { label: string; tone: BadgeTone }> = {
  high: { label: "High impact", tone: "negative" },
  medium: { label: "Medium impact", tone: "warning" },
  low: { label: "Low impact", tone: "neutral" },
};

export function leakSeverityMeta(severity: LeakSeverity) {
  return severities[severity] ?? severities.low;
}
