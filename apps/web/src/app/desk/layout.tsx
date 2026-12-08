import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Paper Trade Terminal",
  description:
    "Place and manage virtual NSE/BSE equity orders with transparent pricing and statutory charge estimates.",
};

export default function DeskLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
