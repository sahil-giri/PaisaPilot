import Link from "next/link";
import { buttonStyles, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";

const suggestions = [
  "Why did I spend more on food this month?",
  "Can I afford a ₹20,000 purchase this month?",
  "How do I build my emergency fund faster?",
];

export function CopilotPrompt({ className }: { className?: string }) {
  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Ask Copilot</CardTitle>
          <CardDescription>Get answers about your money in plain language.</CardDescription>
        </div>
      </CardHeader>
      <CardBody className="flex flex-wrap gap-2">
        {suggestions.map((s) => (
          <Link key={s} href="/copilot" className={buttonStyles({ variant: "secondary", size: "sm", className: "h-auto min-h-8 whitespace-normal py-1.5 text-left" })}>
            {s}
          </Link>
        ))}
      </CardBody>
    </Card>
  );
}
