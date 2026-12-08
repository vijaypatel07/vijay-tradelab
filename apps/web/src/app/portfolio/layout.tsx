import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Portfolio Performance",
  description:
    "Analyze virtual portfolio allocation, returns, and investment thesis history.",
};

export default function PortfolioLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
