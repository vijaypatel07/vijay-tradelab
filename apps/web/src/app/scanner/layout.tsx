import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Stock Scanner & Alerts",
  description:
    "Screen NSE/BSE equities and manage price or indicator alerts in Vijay TradeLab.",
};

export default function ScannerLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
