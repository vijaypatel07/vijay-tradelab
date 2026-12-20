import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "S&P1 — AI Stock Analyst (Swing & Positional)",
  description:
    "AI Stock Analyst swing & positional strategy research report for NSE/BSE equities.",
};

export default function Sp1Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
