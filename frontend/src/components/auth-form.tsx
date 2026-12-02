"use client";

import Link from "next/link";
import { useActionState } from "react";
import { Button, Card, CardBody, CardHeader, CardTitle, Input } from "@/components/ui";
import { login, register } from "@/lib/auth/actions";

export function AuthForm({ mode, notice }: { mode: "login" | "register"; notice?: string }) {
  const signingUp = mode === "register";
  const [error, action, pending] = useActionState(signingUp ? register : login, "");
  const title = signingUp ? "Create an account" : "Sign in";

  return (
    <main className="mx-auto grid min-h-dvh max-w-md place-items-center px-4">
      <Card className="w-full">
        <CardHeader><CardTitle>{title}</CardTitle></CardHeader>
        <CardBody>
          {notice && <p role="status" className="mb-4 text-sm text-muted">{notice}</p>}
          <form action={action} className="grid gap-4">
            {signingUp && <Input label="Full name" name="fullName" autoComplete="name" required maxLength={120} />}
            <Input label="Email" name="email" type="email" autoComplete="email" required />
            <Input label="Password" name="password" type="password" required maxLength={128}
              minLength={signingUp ? 8 : undefined}
              autoComplete={signingUp ? "new-password" : "current-password"} />
            {error && <p role="alert" className="text-sm text-loss-600">{error}</p>}
            <Button type="submit" loading={pending}>{title}</Button>
          </form>
          <Link className="mt-4 inline-block text-sm underline" href={signingUp ? "/login" : "/register"}>
            {signingUp ? "Already have an account? Sign in" : "Create an account"}
          </Link>
        </CardBody>
      </Card>
    </main>
  );
}
