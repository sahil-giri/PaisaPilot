import type { LucideIcon } from "lucide-react";
import { Inbox, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

interface StateProps {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}

function StateLayout({
  icon: Icon,
  iconClassName,
  role,
  title,
  description,
  action,
  className,
}: StateProps & { icon: LucideIcon; iconClassName: string; role?: "alert" }) {
  return (
    <div
      role={role}
      className={cn(
        "flex flex-col items-center rounded-card border border-dashed border-line-strong bg-surface px-6 py-12 text-center",
        className,
      )}
    >
      <span className={cn("grid size-11 place-items-center rounded-full", iconClassName)}>
        <Icon className="size-5" aria-hidden="true" />
      </span>
      <h2 className="mt-4 font-display text-lg font-semibold">{title}</h2>
      {description && <p className="mt-1 max-w-[52ch] text-sm text-muted">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

/** Nothing to show yet: say what the person can do about it. */
export function EmptyState({ icon = Inbox, ...props }: StateProps & { icon?: LucideIcon }) {
  return <StateLayout icon={icon} iconClassName="bg-pilot-50 text-pilot-600" {...props} />;
}

/** Something failed: say what happened and offer a way forward. */
export function ErrorState(props: StateProps) {
  return <StateLayout role="alert" icon={TriangleAlert} iconClassName="bg-loss-100 text-loss-600" {...props} />;
}
