import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "S&P1 · AI Stock Analyst Screener",
  description:
    "Scan Nifty 500 for S&P1 AI Stock Analyst BUY signals (Swing & Positional) and inspect complete live stock info on click.",
};

export default function Sp1Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
