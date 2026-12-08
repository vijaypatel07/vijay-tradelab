import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Interactive Stock Charts",
  description:
    "Explore NSE/BSE price charts, indicators, and market data for virtual trading research.",
};

export default function ChartLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
