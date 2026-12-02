import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export const SESSION_COOKIE = "paisapilot_session";

export async function requireSessionToken() {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) redirect("/login");
  return token;
}

/** Call only after FastAPI has verified the token. Only the deadline leaves the server. */
export async function sessionExpiry() {
  const token = await requireSessionToken();
  let seconds: unknown;
  try {
    const payload = Buffer.from(token.split(".")[1], "base64url").toString("utf8");
    seconds = JSON.parse(payload).exp;
  } catch {
    redirect("/login?expired=1");
  }
  if (typeof seconds !== "number" || !Number.isSafeInteger(seconds) || seconds <= Date.now() / 1000) {
    redirect("/login?expired=1");
  }
  return seconds * 1000;
}
