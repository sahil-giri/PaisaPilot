import { PrivateLink } from "@/components/layout/private-link";
import { logout } from "@/lib/auth/actions";
import { Brand } from "./brand";
import { SidebarNav } from "./sidebar-nav";

/** Shared between the desktop sidebar and the mobile drawer. */
export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col gap-8 bg-ink px-4 py-6 text-white">
      <Brand className="px-2" />
      <div className="-mr-2 flex-1 overflow-y-auto pr-2">
        <SidebarNav onNavigate={onNavigate} />
      </div>
      <div className="flex items-center justify-between gap-4 px-2 text-sm">
        <PrivateLink href="/settings" onClick={onNavigate} className="hover:underline">Accounts &amp; profile</PrivateLink>
        <form action={logout}>
          <button type="submit" className="whitespace-nowrap hover:underline">Sign out</button>
        </form>
      </div>
    </div>
  );
}
