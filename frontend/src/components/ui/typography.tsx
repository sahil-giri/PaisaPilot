import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

type HeadingSize = "page" | "section" | "subsection";

const headingSizes: Record<HeadingSize, string> = {
  page: "text-3xl sm:text-4xl font-bold tracking-tight leading-[1.1]",
  section: "text-xl font-semibold leading-tight",
  subsection: "text-base font-semibold leading-snug",
};

export function Heading({
  as: Tag = "h2",
  size = "section",
  className,
  ...props
}: HTMLAttributes<HTMLHeadingElement> & {
  as?: "h1" | "h2" | "h3" | "h4";
  size?: HeadingSize;
}) {
  return <Tag className={cn("font-display text-ink", headingSizes[size], className)} {...props} />;
}

type TextVariant = "body" | "muted" | "small";

const textVariants: Record<TextVariant, string> = {
  body: "text-base text-ink-soft",
  muted: "text-sm text-muted",
  small: "text-xs text-muted",
};

export function Text({
  variant = "body",
  className,
  ...props
}: HTMLAttributes<HTMLParagraphElement> & { variant?: TextVariant }) {
  // Cap line length for readability (<80 chars).
  return <p className={cn("max-w-[65ch]", textVariants[variant], className)} {...props} />;
}
