import { Sparkles } from "lucide-react";
import { Badge, Card, CardBody, CardDescription, CardTitle, EmptyState } from "@/components/ui";
import { getNavItem } from "@/config/navigation";
import { PageHeader } from "./page-header";

/**
 * Shared "coming soon" page for routes whose backend does not exist yet.
 * Each feature page is a one-liner, so replacing a placeholder with the real
 * screen never touches routing or navigation.
 */
export function FeaturePlaceholder({ href }: { href: string }) {
  const { preview } = getNavItem(href);

  return (
    <>
      <PageHeader href={href} />
      {preview ? (
        <Card as="div">
          <CardBody className="p-6 sm:p-8">
            <Badge tone="info">
              <Sparkles className="size-3" aria-hidden="true" />
              In development
            </Badge>
            <CardTitle className="mt-4 text-2xl">{preview.headline}</CardTitle>
            <CardDescription className="text-base">Here is what you will be able to answer:</CardDescription>
            <ul className="mt-5 grid gap-3 sm:grid-cols-3">
              {preview.questions.map((q) => (
                <li key={q} className="rounded-tile border border-line bg-paper px-4 py-3 text-sm text-ink-soft">
                  {q}
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : (
        <EmptyState title="Nothing here yet" description="This section has no content." />
      )}
    </>
  );
}
