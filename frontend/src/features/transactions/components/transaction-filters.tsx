import Form from "next/form";
import Link from "next/link";
import { Button, buttonStyles, Card, CardBody, Input, Select } from "@/components/ui";
import type { Category, TransactionQuery } from "@/types/transactions";
import { hasActiveFilters } from "../filters";

/**
 * Filter bar. A plain GET form (next/form): submitting navigates to
 * /transactions?q=…&type=…, so the URL is the state: shareable, refresh safe,
 * and it works before JavaScript loads. Page number is not a field, so every
 * new search starts on page 1.
 */
export function TransactionFilters({ query, categories }: { query: TransactionQuery; categories: Category[] }) {
  const spending = categories.filter((c) => c.type === "expense");
  const income = categories.filter((c) => c.type === "income");
  const knownCategory = !query.categoryId || categories.some((c) => c.id === query.categoryId);

  return (
    <Card as="div">
      <CardBody>
        {/* Remount when the URL changes so the fields always show what is applied (e.g. after "Clear"). */}
        <Form
          action="/transactions"
          key={JSON.stringify([query.q, query.type, query.categoryId, query.dateFrom, query.dateTo])}
          aria-label="Filter transactions"
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-[2fr_1fr_1.3fr_1fr_1fr]"
        >
          <Input
            label="Search"
            name="q"
            type="search"
            defaultValue={query.q ?? ""}
            placeholder="Merchant or payee"
            maxLength={100}
            autoComplete="off"
          />
          <Select label="Type" name="type" defaultValue={query.type ?? ""}>
            <option value="">All</option>
            <option value="expense">Money out</option>
            <option value="income">Money in</option>
          </Select>
          <Select label="Category" name="categoryId" defaultValue={query.categoryId ?? ""}>
            <option value="">All categories</option>
            {!knownCategory && <option value={query.categoryId}>Unknown category</option>}
            <optgroup label="Spending">
              {spending.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </optgroup>
            <optgroup label="Income">
              {income.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </optgroup>
          </Select>
          <Input label="From" name="dateFrom" type="date" defaultValue={query.dateFrom ?? ""} />
          <Input label="To" name="dateTo" type="date" defaultValue={query.dateTo ?? ""} />

          <div className="flex flex-wrap items-center gap-3 sm:col-span-2 lg:col-span-5">
            <Button type="submit">Apply filters</Button>
            {hasActiveFilters(query) && (
              <Link href="/transactions" className={buttonStyles({ variant: "ghost" })}>
                Clear filters
              </Link>
            )}
          </div>
        </Form>
      </CardBody>
    </Card>
  );
}
