import { apiFetch } from "@/lib/api/client";
import { config } from "@/lib/config";
import { mockCategories } from "@/mocks/transactions";
import type { Category } from "@/types/transactions";

/**
 * Category list used by filters (and, later, analytics and recategorisation).
 * UI code depends on this interface only, never on fetch() or mock files.
 */
export interface CategoriesService {
  list(): Promise<Category[]>;
}

const mockCategoriesService: CategoriesService = {
  async list() {
    return mockCategories;
  },
};

/** Expected FastAPI route: GET {API_BASE_URL}/categories */
const httpCategoriesService: CategoriesService = {
  list() {
    return apiFetch<Category[]>("/categories");
  },
};

export const categoriesService: CategoriesService = config.useMocks
  ? mockCategoriesService
  : httpCategoriesService;
