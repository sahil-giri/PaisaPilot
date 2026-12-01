import type { Metadata } from "next";
import { FeaturePlaceholder } from "@/components/layout/feature-placeholder";

export const metadata: Metadata = { title: "Stress test" };

export default function Page() {
  return <FeaturePlaceholder href="/stress-test" />;
}
