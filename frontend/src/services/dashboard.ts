import { apiFetch } from "@/lib/api/client";
import { config } from "@/lib/config";
import { mockDashboardOverview } from "@/mocks/dashboard";
import type { DashboardOverview } from "@/types/finance";

/**
 * Contract between the dashboard UI and wherever its data comes from.
 * UI code depends on this interface only, never on fetch() or mock files.
 */
export interface DashboardService {
  getOverview(): Promise<DashboardOverview>;
}

const mockDashboardService: DashboardService = {
  async getOverview() {
    return mockDashboardOverview;
  },
};

/** Expected FastAPI route: GET {API_BASE_URL}/dashboard/overview */
const httpDashboardService: DashboardService = {
  getOverview() {
    return apiFetch<DashboardOverview>("/dashboard/overview");
  },
};

export const dashboardService: DashboardService = config.useMocks
  ? mockDashboardService
  : httpDashboardService;
