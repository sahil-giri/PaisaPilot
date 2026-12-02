import { apiFetch } from "@/lib/api/client";
import { withQuery } from "@/lib/api/query";
import { config } from "@/lib/config";
import { mockTransactions, queryMockTransactions } from "@/mocks/transactions";
import type { TransactionList, TransactionQuery } from "@/types/transactions";

/**
 * Contract between the Transactions UI and wherever its data comes from.
 * UI code depends on this interface only, never on fetch() or mock files.
 */
export interface TransactionsService {
  list(query?: TransactionQuery): Promise<TransactionList>;
}

const mockTransactionsService: TransactionsService = {
  async list(query = {}) {
    return queryMockTransactions(mockTransactions, query);
  },
};

/**
 * Expected FastAPI route: GET {API_BASE_URL}/transactions
 * Query params (all optional, camelCase): q, categoryId, type, dateFrom, dateTo, page, pageSize.
 * See docs/transactions-api-contract.md.
 */
const httpTransactionsService: TransactionsService = {
  list(query = {}) {
    return apiFetch<TransactionList>(
      withQuery("/transactions", {
        q: query.q,
        categoryId: query.categoryId,
        type: query.type,
        dateFrom: query.dateFrom,
        dateTo: query.dateTo,
        page: query.page,
        pageSize: query.pageSize,
      }),
    );
  },
};

export const transactionsService: TransactionsService = config.useMocks
  ? mockTransactionsService
  : httpTransactionsService;
