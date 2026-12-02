import { Suspense } from "react";
import { AuthForm } from "@/components/auth-form";

type Props = { searchParams: Promise<{ registered?: string; expired?: string }> };

async function LoginForm({ searchParams }: Props) {
  const query = await searchParams;
  const notice = query.registered === "1" ? "Account created. Sign in to continue."
    : query.expired === "1" ? "Your session ended. Sign in again." : undefined;
  return <AuthForm mode="login" notice={notice} />;
}

export default function LoginPage(props: Props) {
  return <Suspense fallback={<p role="status">Loading sign-in…</p>}><LoginForm {...props} /></Suspense>;
}
