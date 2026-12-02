import { formatPercent } from "@/lib/format";
import type { IsoDate, YearMonth } from "@/types/finance";

/** A ratio as a percentage with a real minus sign: 0.264 -> "26%", -0.05 -> "−5%". */
export function formatRate(ratio: number): string {
  return formatPercent(ratio).replace("-", "\u2212");
}

/** "2026-10" -> the first day of that month, so it can go through the date formatters in `lib/format`. */
export const monthStart = (month: YearMonth): IsoDate => `${month}-01`;

/**
 * True when `asOf` falls inside `month` before its last day, i.e. that month's figures are
 * still growing. Presentation only: it decides whether to show a "month in progress" note.
 */
export function isMonthInProgress(asOf: IsoDate, month: YearMonth): boolean {
  if (asOf.slice(0, 7) !== month) return false;
  const year = Number(month.slice(0, 4));
  const monthNumber = Number(month.slice(5, 7));
  const daysInMonth = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  return Number(asOf.slice(8, 10)) < daysInMonth;
}

/** A 0–1 share as a percentage, but never a misleading "0%" for something that is not zero. */
export function formatShare(share: number): string {
  return share > 0 && share < 0.01 ? "<1%" : formatPercent(share);
}
