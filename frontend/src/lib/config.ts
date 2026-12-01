/**
 * Runtime configuration. Only NEXT_PUBLIC_* values are read here, so nothing
 * in this file can ever contain a secret. API keys / tokens belong on the
 * FastAPI side, never in the browser bundle.
 */
export const config = {
  apiBaseUrl: (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1").replace(/\/$/, ""),
  /** Mocks stay ON by default so the UI works before the backend exists. */
  useMocks: (process.env.NEXT_PUBLIC_USE_MOCKS ?? "true") !== "false",
  requestTimeoutMs: 10_000,
} as const;
