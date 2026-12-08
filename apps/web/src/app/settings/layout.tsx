import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Profile & Workspace Settings",
  description:
    "Manage your Vijay TradeLab profile, accessibility preferences, workspace layout, and data settings.",
};

export default function SettingsLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return children;
}
