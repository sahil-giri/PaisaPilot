/**
 * API contract types for Money Leaks.
 *
 * Same rules as `finance.ts`: these are the shapes the frontend EXPECTS from
 * FastAPI (camelCase JSON, amounts in rupees). Full endpoint documentation for
 * the backend lives in `docs/leaks-api-contract.md`.
 *
 * `MoneyLeak` (finance.ts) is the short form the dashboard shows; `LeakDetail`
 * extends it, so a leak from `GET /leaks` can be shown anywhere a `MoneyLeak` can.
 */
import type { IsoDate, MoneyLeak, Rupees } from "./finance";

/** How much the leak matters, decided by the backend from its yearly cost. */
export type LeakSeverity = "high" | "medium" | "low";

/** One transaction that contributed to a leak (a snapshot, so the UI needs no second request). */
export interface LeakEvidence {
  /** Matches `Transaction.id`. */
  transactionId: string;
  date: IsoDate;
  description: string;
  /** Positive rupees. */
  amount: Rupees;
}

export interface LeakDetail extends MoneyLeak {
  /** `estimatedMonthlyLoss * 12`. */
  estimatedAnnualLoss: Rupees;
  severity: LeakSeverity;
  /** Set when every transaction behind the leak is in one category; lets the UI link to Transactions. */
  categoryId?: string;
  /** One or two plain sentences: how the estimate was worked out and what it assumes. */
  basis: string;
  /** One plain sentence: what the person could do about it. */
  suggestion: string;
  /** Total number of transactions behind the leak (may exceed `evidence.length`). */
  occurrences: number;
  /** Up to 10 contributing transactions, newest first. */
  evidence: LeakEvidence[];
}

export interface LeakReport {
  /** Date the analysis was calculated for. */
  asOf: IsoDate;
  /** First day of the first month analysed. */
  periodStart: IsoDate;
  /** Number of calendar months of transactions the analysis looked at. 0 = no data yet. */
  monthsAnalysed: number;
  /** Sum of every leak's `estimatedMonthlyLoss`. */
  totalMonthlyLoss: Rupees;
  /** `totalMonthlyLoss * 12`. */
  totalAnnualLoss: Rupees;
  /** Biggest `estimatedMonthlyLoss` first. Empty when nothing was found. */
  leaks: LeakDetail[];
}
