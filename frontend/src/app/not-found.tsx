import Link from "next/link";
import { buttonStyles, EmptyState } from "@/components/ui";

export default function NotFound() {
  return (
    <main className="mx-auto grid min-h-dvh max-w-xl place-items-center px-4">
      <EmptyState
        title="That page doesn't exist"
        description="The link may be out of date, or the page may have moved."
        action={
          <Link href="/dashboard" className={buttonStyles()}>
            Go to dashboard
          </Link>
        }
      />
    </main>
  );
}
