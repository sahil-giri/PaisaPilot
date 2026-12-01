import type { Metadata } from "next";
import { FeaturePlaceholder } from "@/components/layout/feature-placeholder";

export const metadata: Metadata = { title: "Money leaks" };

export default function Page() {
  return <FeaturePlaceholder href="/leaks" />;
}
