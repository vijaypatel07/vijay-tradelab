import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Paper Trading",
  description:
    "Buy and sell NSE/BSE stocks with virtual funds using market and limit orders.",
};

export default function DeskLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
