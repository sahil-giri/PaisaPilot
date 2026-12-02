import type { IsoDate } from "@/types/finance";
import type { TransactionQuery, TransactionType } from "@/types/transactions";

/**
 * URL <-> filter state for the Transactions page.
 *
 * The URL is the single source of truth: `/transactions?q=swiggy&type=expense&page=2`.
 * Parameter names are identical to the GET /transactions query parameters, so the
 * page URL and the API call read the same. Everything coming from the URL is
 * untrusted: anything malformed is dropped rather than passed to the backend.
 */

export const PAGE_SIZE = 20;
const MAX_SEARCH_LENGTH = 100;
const MAX_PAGE = 10_000;

export type SearchParams = Record<string, string | string[] | undefined>;

const CATEGORY_ID = /^[a-z0-9][a-z0-9-]{0,49}$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

const first = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

function parseDate(value: string | undefined): IsoDate | undefined {
  if (!value || !ISO_DATE.test(value)) return undefined;
  // Rejects impossible dates like 2026-02-31 (Date would roll them over).
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isNaN(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== value ? undefined : value;
}

function parseType(value: string | undefined): TransactionType | undefined {
  return value === "income" || value === "expense" ? value : undefined;
}

/** Turn raw search params into a clean query. Never throws. */
export function parseTransactionFilters(params: SearchParams): TransactionQuery {
  const q = first(params.q)?.trim().slice(0, MAX_SEARCH_LENGTH) || undefined;
  const rawCategory = first(params.categoryId)?.trim();
  const categoryId = rawCategory && CATEGORY_ID.test(rawCategory) ? rawCategory : undefined;
  const type = parseType(first(params.type));

  let dateFrom = parseDate(first(params.dateFrom));
  let dateTo = parseDate(first(params.dateTo));
  if (dateFrom && dateTo && dateFrom > dateTo) [dateFrom, dateTo] = [dateTo, dateFrom];

  const rawPage = Number.parseInt(first(params.page) ?? "", 10);
  const page = Number.isFinite(rawPage) && rawPage >= 1 ? Math.min(rawPage, MAX_PAGE) : 1;

  return { q, categoryId, type, dateFrom, dateTo, page, pageSize: PAGE_SIZE };
}

export function hasActiveFilters(query: TransactionQuery): boolean {
  return Boolean(query.q || query.categoryId || query.type || query.dateFrom || query.dateTo);
}

/** Canonical page URL for a set of filters. Defaults (page 1, no filters) are omitted. */
export function transactionsHref(query: TransactionQuery, page = 1): string {
  const search = new URLSearchParams();
  if (query.q) search.set("q", query.q);
  if (query.type) search.set("type", query.type);
  if (query.categoryId) search.set("categoryId", query.categoryId);
  if (query.dateFrom) search.set("dateFrom", query.dateFrom);
  if (query.dateTo) search.set("dateTo", query.dateTo);
  if (page > 1) search.set("page", String(page));
  const qs = search.toString();
  return qs ? `/transactions?${qs}` : "/transactions";
}
