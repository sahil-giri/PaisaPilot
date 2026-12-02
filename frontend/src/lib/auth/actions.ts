"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { ApiError, apiFetch } from "@/lib/api/client";
import { SESSION_COOKIE } from "@/lib/auth/session";
import type { User } from "@/types/finance";

interface LoginResponse {
  accessToken: string;
  tokenType: "bearer";
  expiresIn: number;
}

function field(form: FormData, name: string) {
  const value = form.get(name);
  return typeof value === "string" ? value : "";
}

export async function login(_previous: string, form: FormData): Promise<string> {
  const email = field(form, "email").trim();
  const password = field(form, "password");
  let session: LoginResponse;

  try {
    session = await apiFetch<LoginResponse>("/auth/login", { json: { email, password } });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return "Email or password is incorrect.";
    if (error instanceof ApiError && error.status === 422) return "Enter a valid email and password.";
    return "Sign-in is temporarily unavailable. Try again.";
  }

  if (!session?.accessToken || session.tokenType !== "bearer" ||
      !Number.isSafeInteger(session.expiresIn) || session.expiresIn <= 0) {
    return "Sign-in is temporarily unavailable. Try again.";
  }
  (await cookies()).set(SESSION_COOKIE, session.accessToken, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: session.expiresIn,
  });
  redirect("/dashboard");
}

export async function register(_previous: string, form: FormData): Promise<string> {
  const fullName = field(form, "fullName").trim();
  const email = field(form, "email").trim();
  const password = field(form, "password");
  try {
    await apiFetch<User>("/auth/register", { json: { fullName, email, password } });
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) return "An account already exists for this email.";
    if (error instanceof ApiError && error.status === 422) return "Check your name, email and password.";
    return "Registration is temporarily unavailable. Try again.";
  }
  redirect("/login?registered=1");
}

export async function logout() {
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/login");
}
