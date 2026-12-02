import { Amount, Badge } from "@/components/ui";
import { formatFullDate } from "@/lib/format";
import type { Category, PaymentMethod, Transaction } from "@/types/transactions";

const methodLabel: Record<PaymentMethod, string> = {
  upi: "UPI",
  card: "Card",
  net_banking: "Net banking",
  auto_debit: "Auto-debit",
  cash: "Cash",
  other: "Other",
};

/**
 * One page of transactions. A real <table> for screen readers; the category
 * and payment-method columns fold away on narrow screens (category moves under
 * the description) so nothing scrolls sideways on a phone.
 */
export function TransactionsTable({
  transactions,
  categories,
}: {
  transactions: Transaction[];
  categories: Category[];
}) {
  const byId = new Map(categories.map((c) => [c.id, c]));

  return (
    <table className="w-full text-sm">
      <caption className="sr-only">Transactions, newest first</caption>
      <thead className="border-b border-line bg-paper text-left text-xs font-medium text-muted">
        <tr>
          <th scope="col" className="px-4 py-3 sm:px-5">
            Date
          </th>
          <th scope="col" className="px-2 py-3">
            Description
          </th>
          <th scope="col" className="hidden px-2 py-3 md:table-cell">
            Category
          </th>
          <th scope="col" className="hidden px-2 py-3 lg:table-cell">
            Method
          </th>
          <th scope="col" className="px-4 py-3 text-right sm:px-5">
            Amount
          </th>
        </tr>
      </thead>
      <tbody className="divide-y divide-line">
        {transactions.map((t) => {
          const category = byId.get(t.categoryId);
          const categoryText = category?.label ?? "Uncategorised";
          const isIncome = t.type === "income";
          return (
            <tr key={t.id}>
              <td className="tabular whitespace-nowrap px-4 py-3 align-top text-muted sm:px-5">
                {formatFullDate(t.date)}
              </td>
              <td className="px-2 py-3 align-top">
                <p className="font-medium">{t.description}</p>
                <p className="mt-0.5 text-xs text-muted md:hidden">{categoryText}</p>
              </td>
              <td className="hidden px-2 py-3 align-top md:table-cell">
                <Badge tone={isIncome ? "positive" : "neutral"}>{categoryText}</Badge>
              </td>
              <td className="hidden px-2 py-3 align-top text-muted lg:table-cell">
                {t.paymentMethod ? methodLabel[t.paymentMethod] : "—"}
              </td>
              <td className="whitespace-nowrap px-4 py-3 text-right align-top sm:px-5">
                {/* Sign + words, not just colour, say which way the money moved. */}
                <span className={isIncome ? "text-gain-600" : undefined}>
                  <span aria-hidden="true">{isIncome ? "+" : "−"}</span>
                  <span className="sr-only">{isIncome ? "Money in " : "Money out "}</span>
                  <Amount value={t.amount} />
                </span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
