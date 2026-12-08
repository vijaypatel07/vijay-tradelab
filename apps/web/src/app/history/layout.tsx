import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Trade History",
  description:
    "Review virtual orders, executions, and trade outcomes in your persistent paper-trading ledger.",
};

export default function HistoryLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
