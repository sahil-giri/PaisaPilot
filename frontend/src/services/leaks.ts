import { apiFetch } from "@/lib/api/client";
import { config } from "@/lib/config";
import { mockLeakReport } from "@/mocks/leaks";
import type { LeakReport } from "@/types/leaks";

/**
 * Contract between the Money Leaks UI and wherever its data comes from.
 * UI code depends on this interface only, never on fetch() or mock files.
 */
export interface LeaksService {
  getReport(): Promise<LeakReport>;
}

const mockLeaksService: LeaksService = {
  async getReport() {
    return mockLeakReport;
  },
};

/** Expected FastAPI route: GET {API_BASE_URL}/leaks. See docs/leaks-api-contract.md. */
const httpLeaksService: LeaksService = {
  getReport() {
    return apiFetch<LeakReport>("/leaks");
  },
};

export const leaksService: LeaksService = config.useMocks ? mockLeaksService : httpLeaksService;
