export const config = {
  apiBaseUrl: (
    process.env.PAISAPILOT_API_BASE_URL ??
    process.env.NEXT_PUBLIC_API_BASE_URL ??
    "http://127.0.0.1:8000/api/v1"
  ).replace(/\/$/, ""),
  requestTimeoutMs: 10_000,
} as const;
