import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Quant Trading Analytics",
  description:
    "Review performance statistics and risk-adjusted metrics from your virtual trading activity.",
};

export default function AnalyticsLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
