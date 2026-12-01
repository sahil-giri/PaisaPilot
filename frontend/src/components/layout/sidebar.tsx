import { Badge } from "@/components/ui";
import { config } from "@/lib/config";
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
      {config.useMocks && (
        <div className="px-2">
          <Badge tone="warning">Sample data</Badge>
          <p className="mt-2 text-xs text-white/55">Figures shown here are examples, not your real accounts.</p>
        </div>
      )}
    </div>
  );
}
