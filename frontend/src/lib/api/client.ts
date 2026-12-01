import { config } from "@/lib/config";

/** Thrown for any non-2xx response or network failure. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail?: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

/**
 * The single place the frontend talks HTTP to the FastAPI backend.
 * Presentation components never call this directly; they go through
 * `src/services/*`, which makes swapping mock <-> real a one-line change.
 */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const url = `${config.apiBaseUrl}${path.startsWith("/") ? path : `/${path}`}`;

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: { Accept: "application/json", ...init.headers },
      cache: "no-store",
      signal: init.signal ?? AbortSignal.timeout(config.requestTimeoutMs),
    });
  } catch (cause) {
    throw new ApiError("Could not reach the PaisaPilot API.", 0, cause);
  }

  if (!response.ok) {
    // FastAPI returns { detail: ... } for errors.
    const body = await response.json().catch(() => undefined);
    throw new ApiError(`Request failed with status ${response.status}.`, response.status, body);
  }

  return (await response.json()) as T;
}
