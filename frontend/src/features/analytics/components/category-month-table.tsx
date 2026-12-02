import { Amount, Card, CardBody, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { formatMonthShort } from "@/lib/format";
import type { CategoryTrend, MonthlyTrendPoint } from "@/types/analytics";

/** Darkest cell tint, as a percentage of the accent colour. Low enough that the figures stay readable. */
const MAX_TINT = 24;

/**
 * Month-by-month spending for every category. Each row is tinted between its OWN lowest and
 * highest month, so a steady category (rent) stays plain and what stands out is which categories swing,
 * not simply which are big (the bars above already show size). The bottom row is the API's monthly `expenses`, so it ties to the charts.
 * Wide on purpose: it scrolls sideways inside the card on small screens, with the category
 * column pinned.
 */
export function CategoryMonthTable({
  categories,
  monthly,
  className,
}: {
  categories: CategoryTrend[];
  monthly: MonthlyTrendPoint[];
  className?: string;
}) {
  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Month by month</CardTitle>
          <CardDescription>
            Darker cells are a category&rsquo;s priciest months. Plain rows barely change.
          </CardDescription>
        </div>
      </CardHeader>
      <CardBody>
        <div className="-mx-1 overflow-x-auto px-1">
          <table className="w-full min-w-[40rem] border-separate border-spacing-0 text-sm">
            <caption className="sr-only">Spending by category and month</caption>
            <thead>
              <tr>
                <th
                  scope="col"
                  className="sticky left-0 z-10 bg-surface py-2 pr-3 text-left text-xs font-medium text-muted"
                >
                  Category
                </th>
                {monthly.map((p) => (
                  <th key={p.month} scope="col" className="px-2 py-2 text-right text-xs font-medium text-muted">
                    {formatMonthShort(p.month)}
                  </th>
                ))}
                <th scope="col" className="py-2 pl-3 text-right text-xs font-medium text-muted">
                  Average
                </th>
              </tr>
            </thead>
            <tbody>
              {categories.map((c) => {
                const byMonth = new Map(c.monthly.map((m) => [m.month, m.amount]));
                const amounts = c.monthly.map((m) => m.amount);
                const low = Math.min(...amounts);
                const spread = Math.max(...amounts) - low;
                return (
                  <tr key={c.categoryId}>
                    <th
                      scope="row"
                      className="sticky left-0 z-10 whitespace-nowrap border-t border-line bg-surface py-2.5 pr-3 text-left font-medium"
                    >
                      {c.category}
                    </th>
                    {monthly.map((p) => {
                      const amount = byMonth.get(p.month) ?? 0;
                      return (
                        <td
                          key={p.month}
                          className="border-t border-line px-2 py-2.5 text-right"
                          style={{
                            backgroundColor: `color-mix(in srgb, var(--color-pilot-500) ${spread > 0 ? Math.round(((amount - low) / spread) * MAX_TINT) : 0}%, transparent)`,
                          }}
                        >
                          <Amount value={amount} className="text-sm font-medium" />
                        </td>
                      );
                    })}
                    <td className="whitespace-nowrap border-t border-line py-2.5 pl-3 text-right">
                      <Amount value={c.monthlyAverage} className="text-sm text-ink-soft" />
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <th
                  scope="row"
                  className="sticky left-0 z-10 border-t border-line-strong bg-surface py-2.5 pr-3 text-left font-semibold"
                >
                  Total spent
                </th>
                {monthly.map((p) => (
                  <td key={p.month} className="border-t border-line-strong px-2 py-2.5 text-right">
                    <Amount value={p.expenses} className="text-sm" />
                  </td>
                ))}
                <td className="border-t border-line-strong" />
              </tr>
            </tfoot>
          </table>
        </div>
      </CardBody>
    </Card>
  );
}
