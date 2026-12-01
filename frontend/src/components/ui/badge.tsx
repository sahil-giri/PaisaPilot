import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type BadgeTone = "neutral" | "info" | "positive" | "warning" | "negative";

const tones: Record<BadgeTone, string> = {
  neutral: "bg-paper text-ink-soft ring-line-strong",
  info: "bg-pilot-50 text-pilot-700 ring-pilot-100",
  positive: "bg-gain-100 text-gain-600 ring-gain-600/20",
  warning: "bg-marigold-100 text-marigold-700 ring-marigold-500/30",
  negative: "bg-loss-100 text-loss-600 ring-loss-600/20",
};

export function Badge({
  tone = "neutral",
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { tone?: BadgeTone }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset",
        tones[tone],
        className,
      )}
      {...props}
    />
  );
}
