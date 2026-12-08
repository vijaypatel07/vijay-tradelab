import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Virtual Holdings",
  description:
    "Track virtual equity positions, holding duration, and mark-to-market performance.",
};

export default function HoldingsLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
