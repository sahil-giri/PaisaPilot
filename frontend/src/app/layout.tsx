import type { Metadata, Viewport } from "next";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/instrument-sans";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "PaisaPilot", template: "%s · PaisaPilot" },
  description: "Understand where your money goes, what it's doing, and what to do next.",
};

export const viewport: Viewport = {
  themeColor: "#101936",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN">
      <body className="min-h-dvh">{children}</body>
    </html>
  );
}
