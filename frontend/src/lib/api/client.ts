import "server-only";

import { redirect } from "next/navigation";
import { requireSessionToken } from "@/lib/auth/session";
import { config } from "@/lib/config";

export class ApiError extends Error {
  constructor(readonly status: number) {
    super(status ? `PaisaPilot API returned ${status}.` : "Could not reach the PaisaPilot API.");
    this.name = "ApiError";
  }
}

/** Private calls use the current request's session and bypass shared caches. */
export async function apiFetch<T>(
  path: string,
  options: { json?: object; method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE" } = {},
): Promise<T> {
  const publicAuth = path === "/auth/login" || path === "/auth/register";
  const headers = new Headers({ Accept: "application/json" });
  if (!publicAuth) {
    const token = await requireSessionToken();
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (options.json) headers.set("Content-Type", "application/json");

  let response: Response;
  try {
    response = await fetch(`${config.apiBaseUrl}${path}`, {
      method: options.method ?? (options.json ? "POST" : "GET"),
      headers,
      body: options.json ? JSON.stringify(options.json) : undefined,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(config.requestTimeoutMs),
    });
  } catch {
    throw new ApiError(0);
  }

  if (!publicAuth && response.status === 401) redirect("/login?expired=1");
  if (!response.ok) throw new ApiError(response.status);
  return (await response.json()) as T;
}
