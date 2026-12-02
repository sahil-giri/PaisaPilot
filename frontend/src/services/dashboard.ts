import { apiFetch } from "@/lib/api/client";
import type { DashboardOverview } from "@/types/finance";

export const dashboardService = {
  getOverview: () => apiFetch<DashboardOverview>("/dashboard/overview"),
};
