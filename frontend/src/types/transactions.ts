/**
 * API contract types for Transactions and Categories.
 *
 * Same rules as `finance.ts`: these are the shapes the frontend EXPECTS from
 * FastAPI (camelCase JSON, amounts in rupees). Full endpoint documentation for
 * the backend lives in `docs/transactions-api-contract.md`.
 */
import type { IsoDate, Rupees } from "./finance";

export type TransactionType = "income" | "expense";

/** How the money moved. Optional on Transaction so the backend can omit it when unknown. */
export type PaymentMethod = "upi" | "card" | "net_banking" | "auto_debit" | "cash" | "other";

/**
 * A spending or income category. `id` is a stable, URL-safe slug ("food-dining")
 * that never changes; `label` is display text and may be reworded freely.
 * Always reference categories by `id`, never by label.
 */
export interface Category {
  id: string;
  label: string;
  /** Which kind of transaction can use this category. */
  type: TransactionType;
}

export interface Transaction {
  /** Stable unique id. Opaque to the frontend. */
  id: string;
  /** Calendar date the transaction happened, "YYYY-MM-DD" (no timezone). */
  date: IsoDate;
  /** Merchant or payee as it should read on screen, e.g. "Swiggy". */
  description: string;
  /** Always a positive magnitude; `type` says which direction the money moved. */
  amount: Rupees;
  type: TransactionType;
  /** References `Category.id`. */
  categoryId: string;
  paymentMethod?: PaymentMethod;
}

/** Filters accepted by GET /transactions. Every field is optional. */
export interface TransactionQuery {
  /** Case-insensitive substring match on `description`. */
  q?: string;
  categoryId?: string;
  type?: TransactionType;
  /** Inclusive lower bound on `date`. */
  dateFrom?: IsoDate;
  /** Inclusive upper bound on `date`. */
  dateTo?: IsoDate;
  /** 1-based. Defaults to 1. */
  page?: number;
  /** Defaults to 20, maximum 100. */
  pageSize?: number;
}

/** Totals over EVERY transaction that matches the filters, not just the current page. */
export interface TransactionSummary {
  totalIncome: Rupees;
  totalExpenses: Rupees;
}

export interface TransactionList {
  /** Newest first (date desc, then id desc). */
  items: Transaction[];
  page: number;
  pageSize: number;
  /** Number of transactions matching the filters across all pages. */
  totalItems: number;
  /** 0 when nothing matches. */
  totalPages: number;
  summary: TransactionSummary;
}
