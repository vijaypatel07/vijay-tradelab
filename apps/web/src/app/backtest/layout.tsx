import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Strategy Backtesting",
  description:
    "Test quantitative equity strategies against historical market data in a virtual research environment.",
};

export default function BacktestLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
