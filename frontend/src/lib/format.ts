import type { IsoDate, Rupees } from "@/types/finance";

const inr = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const inrCompact = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  notation: "compact",
  minimumFractionDigits: 0,
  maximumFractionDigits: 1,
});

/** ₹1,24,500 — Indian digit grouping (lakh / crore). */
export function formatINR(amount: Rupees, options: { compact?: boolean } = {}) {
  return (options.compact ? inrCompact : inr).format(amount);
}

/** 0.264 -> "26%" */
export function formatPercent(ratio: number, fractionDigits = 0) {
  return `${(ratio * 100).toFixed(fractionDigits)}%`;
}

/** +4 / −3 / 0, using a real minus sign for typography. */
export function formatSigned(value: number) {
  if (value > 0) return `+${value}`;
  if (value < 0) return `\u2212${Math.abs(value)}`;
  return "0";
}

// Calendar dates are timezone-free ("2026-12-05"), so format them in UTC to
// avoid the off-by-one-day bug when the viewer's timezone is behind UTC.
const dayMonth = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const monthShort = new Intl.DateTimeFormat("en-US", { month: "short", timeZone: "UTC" });
const fullDate = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const monthYear = new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric", timeZone: "UTC" });

export const formatDayMonth = (d: IsoDate) => dayMonth.format(new Date(d));
/** "2026-12-05" -> "5 Dec 2026" */
export const formatFullDate = (d: IsoDate) => fullDate.format(new Date(d));
/** "2026-07" -> "Jul" */
export const formatMonthShort = (yyyyMm: string) => monthShort.format(new Date(`${yyyyMm}-01`));
/** "2026-12-02" -> "December 2026" */
export const formatMonthYear = (d: IsoDate) => monthYear.format(new Date(d));
