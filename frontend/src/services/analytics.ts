import { apiFetch } from "@/lib/api/client";
import { withQuery } from "@/lib/api/query";
import { config } from "@/lib/config";
import { buildAnalytics } from "@/mocks/analytics";
import { MOCK_AS_OF, mockCategories, mockTransactions } from "@/mocks/transactions";
import type { AnalyticsQuery, AnalyticsReport, AnalyticsSummary, CategoryTrend, MonthlyTrendPoint } from "@/types/analytics";

/** How many months the page asks for. Sent explicitly to every endpoint so all three describe the same window. */
export const ANALYTICS_MONTHS = 6;

/**
 * Contract between the Analytics UI and wherever its data comes from.
 * UI code depends on this interface only, never on fetch() or mock files.
 */
export interface AnalyticsService {
  getReport(): Promise<AnalyticsReport>;
}

const mockAnalyticsService: AnalyticsService = {
  async getReport() {
    return buildAnalytics(mockTransactions, mockCategories, MOCK_AS_OF, ANALYTICS_MONTHS);
  },
};

/**
 * PROPOSED FastAPI routes (NOT confirmed with the backend yet; see docs/analytics-api-contract.md).
 * If Madhav's existing routes are named differently, change them here and nowhere else.
 */
const PATHS = {
  summary: "/analytics/summary",
  monthlyTrends: "/analytics/monthly-trends",
  categories: "/analytics/categories",
} as const;

/** Three requests in parallel, combined into the one report the UI renders. Any failure fails the page. */
const httpAnalyticsService: AnalyticsService = {
  async getReport() {
    const query: AnalyticsQuery = { months: ANALYTICS_MONTHS };
    const [summary, monthly, categories] = await Promise.all([
      apiFetch<AnalyticsSummary>(withQuery(PATHS.summary, { ...query })),
      apiFetch<MonthlyTrendPoint[]>(withQuery(PATHS.monthlyTrends, { ...query })),
      apiFetch<CategoryTrend[]>(withQuery(PATHS.categories, { ...query })),
    ]);
    return { summary, monthly, categories };
  },
};

export const analyticsService: AnalyticsService = config.useMocks ? mockAnalyticsService : httpAnalyticsService;
