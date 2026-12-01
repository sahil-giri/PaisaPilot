import {
  CalendarDays,
  ChartNoAxesCombined,
  Droplets,
  LayoutDashboard,
  type LucideIcon,
  MessageSquareText,
  ReceiptIndianRupee,
  ShieldAlert,
  Split,
  TrendingUp,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  /** Used as the page subtitle so nav and page headers never drift apart. */
  description: string;
  icon: LucideIcon;
  /** Shown on placeholder pages until the feature ships. */
  preview?: { headline: string; questions: string[] };
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

export const navGroups: NavGroup[] = [
  {
    label: "Overview",
    items: [
      {
        href: "/dashboard",
        label: "Dashboard",
        description: "Your money at a glance.",
        icon: LayoutDashboard,
      },
      {
        href: "/transactions",
        label: "Transactions",
        description: "Every rupee in and out, in one place.",
        icon: ReceiptIndianRupee,
        preview: {
          headline: "Your transactions will live here",
          questions: [
            "What did I spend on last week?",
            "Which payments were categorised wrongly?",
            "Where did that ₹4,200 go?",
          ],
        },
      },
      {
        href: "/analytics",
        label: "Analytics",
        description: "See where your money goes and how it changes.",
        icon: ChartNoAxesCombined,
        preview: {
          headline: "Spending and income analytics are on the way",
          questions: [
            "How does this month compare with the last six?",
            "Which categories grow fastest?",
            "How steady is my income?",
          ],
        },
      },
    ],
  },
  {
    label: "Insights",
    items: [
      {
        href: "/leaks",
        label: "Money leaks",
        description: "Find the money quietly slipping away.",
        icon: Droplets,
        preview: {
          headline: "The Money Leak Detector is being built",
          questions: [
            "Which subscriptions am I paying for but not using?",
            "How much do fees and interest cost me each year?",
            "Am I paying for the same thing twice?",
          ],
        },
      },
      {
        href: "/forecast",
        label: "Forecast",
        description: "Where your balance is heading.",
        icon: TrendingUp,
        preview: {
          headline: "Forecasting is coming soon",
          questions: [
            "Will I run short before the month ends?",
            "What will my savings look like in a year?",
            "Which upcoming bills are the biggest risk?",
          ],
        },
      },
    ],
  },
  {
    label: "Plan",
    items: [
      {
        href: "/stress-test",
        label: "Stress test",
        description: "See how your finances hold up under pressure.",
        icon: ShieldAlert,
        preview: {
          headline: "Stress testing is coming soon",
          questions: [
            "What if my income stopped for three months?",
            "What if my rent went up 15%?",
            "How long could I cover an emergency?",
          ],
        },
      },
      {
        href: "/digital-twin",
        label: "Digital twin",
        description: "Try a decision on a copy of your finances first.",
        icon: Split,
        preview: {
          headline: "Your digital twin is coming soon",
          questions: [
            "What if I bought a car on a 5-year loan?",
            "What if I raised my SIP by ₹5,000?",
            "What if I switched jobs for a pay cut?",
          ],
        },
      },
      {
        href: "/calendar",
        label: "Calendar",
        description: "Bills, EMIs and renewals, laid out by date.",
        icon: CalendarDays,
        preview: {
          headline: "Your financial calendar is coming soon",
          questions: [
            "Which week of the month is the tightest?",
            "When do my annual renewals fall?",
            "What is due before my next salary?",
          ],
        },
      },
    ],
  },
  {
    label: "Assistant",
    items: [
      {
        href: "/copilot",
        label: "Copilot",
        description: "Ask questions about your money in plain language.",
        icon: MessageSquareText,
        preview: {
          headline: "Copilot is coming soon",
          questions: [
            "Can I afford a holiday in March?",
            "Why was my spending higher in October?",
            "What should I fix first?",
          ],
        },
      },
    ],
  },
];

export const navItems: NavItem[] = navGroups.flatMap((g) => g.items);

export function getNavItem(href: string): NavItem {
  const item = navItems.find((i) => i.href === href);
  if (!item) throw new Error(`No navigation entry for ${href}`);
  return item;
}

