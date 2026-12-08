import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "NSE & BSE Market Overview",
  description:
    "Review Indian market benchmarks, market breadth, and NSE/BSE quote freshness in Vijay TradeLab.",
};

export default function MarketsLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
