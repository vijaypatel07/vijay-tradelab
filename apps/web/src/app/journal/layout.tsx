import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Trading Journal",
  description:
    "Record trade theses, reflections, and lessons alongside your virtual trading history.",
};

export default function JournalLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
