"use client";

import { PrivateLink } from "@/components/layout/private-link";
import { usePathname } from "next/navigation";
import { navGroups } from "@/config/navigation";
import { cn } from "@/lib/cn";

/** Client component only because it needs the current pathname for the active state. */
export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <nav aria-label="Main" className="flex flex-col gap-6">
      {navGroups.map((group) => (
        <div key={group.label}>
          <p className="px-3 text-xs font-medium text-white/55">{group.label}</p>
          <ul className="mt-1.5 flex flex-col gap-0.5">
            {group.items.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || pathname.startsWith(`${href}/`);
              return (
                <li key={href}>
                  <PrivateLink
                    href={href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "relative flex items-center gap-3 rounded-control px-3 py-2 text-sm transition-colors focus-visible:outline-marigold-500",
                      active
                        ? "bg-white/10 font-medium text-white"
                        : "text-white/72 hover:bg-white/6 hover:text-white",
                    )}
                  >
                    {active && (
                      <span aria-hidden="true" className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-marigold-500" />
                    )}
                    <Icon className="size-[1.125rem] shrink-0" aria-hidden="true" />
                    {label}
                  </PrivateLink>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}
