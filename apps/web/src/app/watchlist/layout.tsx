import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "NSE & BSE Watchlists",
  description:
    "Organize Indian equities into watchlists and monitor their latest available market data.",
};

export default function WatchlistLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
