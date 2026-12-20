import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "S&P2 — Swing & Positional Signals",
  description:
    "Deterministic Swing & Positional Signals engine with checklist, trade plan, backtest stats & downgrade-only context.",
};

export default function Sp2Layout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
