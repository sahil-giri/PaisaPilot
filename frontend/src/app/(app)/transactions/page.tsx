import type { Metadata } from "next";
import { FeaturePlaceholder } from "@/components/layout/feature-placeholder";

export const metadata: Metadata = { title: "Transactions" };

export default function Page() {
  return <FeaturePlaceholder href="/transactions" />;
}
