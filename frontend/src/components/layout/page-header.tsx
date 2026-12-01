import type { ReactNode } from "react";
import { Heading, Text } from "@/components/ui";
import { getNavItem } from "@/config/navigation";

/** Title + subtitle come from the navigation config so they always match the sidebar. */
export function PageHeader({ href, actions }: { href: string; actions?: ReactNode }) {
  const { label, description } = getNavItem(href);
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <Heading as="h1" size="page">
          {label}
        </Heading>
        <Text variant="muted" className="mt-2 text-base">
          {description}
        </Text>
      </div>
      {actions}
    </header>
  );
}
