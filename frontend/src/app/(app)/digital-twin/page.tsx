import type { Metadata } from "next";
import { FeaturePlaceholder } from "@/components/layout/feature-placeholder";

export const metadata: Metadata = { title: "Digital twin" };

export default function Page() {
  return <FeaturePlaceholder href="/digital-twin" />;
}
