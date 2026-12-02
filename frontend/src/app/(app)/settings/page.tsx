import { Suspense } from "react";
import { Card, CardBody, CardHeader, CardTitle, EmptyState } from "@/components/ui";
import { apiFetch } from "@/lib/api/client";
import { formatDayMonth, formatINR } from "@/lib/format";
import type { Account, FinancialProfile } from "@/types/finance";

async function SettingsContent() {
  const [{ items }, profile] = await Promise.all([
    apiFetch<{ items: Account[] }>("/accounts"),
    apiFetch<FinancialProfile>("/profile"),
  ]);
  const money = (value: string | null) => value === null ? "Not set" : formatINR(value);
  const profileFields = [
    ["Monthly income", money(profile.monthlyIncome)],
    ["Income type", profile.incomeType?.replaceAll("_", " ") ?? "Not set"],
    ["Dependents", profile.dependents],
    ["City tier", profile.cityTier ?? "Not set"],
    ["Tax regime", profile.taxRegime ?? "Not set"],
    ["Risk appetite", profile.riskAppetite ?? "Not set"],
    ["Emergency fund target", `${profile.emergencyFundTargetMonths} months`],
    ["Low-balance threshold", money(profile.lowBalanceThreshold)],
  ] as const;

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      {items.length ? (
        <Card>
          <CardHeader><CardTitle>Accounts</CardTitle></CardHeader>
          <CardBody>
            <ul className="divide-y divide-line">
              {items.map((account) => (
                <li key={account.id} className="flex justify-between gap-4 py-3">
                  <div>
                    <p className="font-medium">{account.name}</p>
                    <p className="text-sm text-muted">
                      {[account.institution, account.accountType.replaceAll("_", " "),
                        account.last4 && `Ending in ${account.last4}`,
                        !account.isActive && "Inactive"].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                  <div className="text-right">
                    <p>{account.currentBalance === null ? "No balance entered" : money(account.currentBalance)}</p>
                    {account.balanceAsOf && <p className="text-sm text-muted">As of {formatDayMonth(account.balanceAsOf)}</p>}
                  </div>
                </li>
              ))}
            </ul>
          </CardBody>
        </Card>
      ) : <EmptyState title="No accounts yet" />}
      {profile.exists ? (
        <Card>
          <CardHeader><CardTitle>Financial profile</CardTitle></CardHeader>
          <CardBody>
            <dl className="divide-y divide-line">
              {profileFields.map(([label, value]) => (
                <div key={label} className="flex justify-between gap-4 py-2 text-sm">
                  <dt className="text-muted">{label}</dt><dd>{value}</dd>
                </div>
              ))}
            </dl>
          </CardBody>
        </Card>
      ) : <EmptyState title="No financial profile yet" />}
    </div>
  );
}

export default function SettingsPage() {
  return (
    <section className="grid gap-5">
      <h1 className="font-display text-3xl font-semibold">Accounts &amp; profile</h1>
      <Suspense fallback={<p role="status">Loading accounts and profile…</p>}>
        <SettingsContent />
      </Suspense>
    </section>
  );
}
