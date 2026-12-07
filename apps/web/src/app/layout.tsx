import type { Metadata, Viewport } from "next";
import { AppShell } from "@/components/AppShell";
import { WorkspaceProvider } from "@/context/WorkspaceContext";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "Vijay TradeLab — Positional & Swing Paper Trading Terminal",
    template: "%s | Vijay TradeLab",
  },
  description:
    "Institutional-grade NSE/BSE virtual paper trading terminal for positional & swing investors: interactive charts, holding duration tracker, permanent multi-year trade history, backtester, and trading journal.",
  icons: {
    icon: "/icon.svg",
    apple: "/apple-icon.svg",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#080d16" },
    { media: "(prefers-color-scheme: light)", color: "#f3f6fb" },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="font-sans antialiased overflow-x-clip">
        <WorkspaceProvider>
          <AppShell>{children}</AppShell>
        </WorkspaceProvider>
      </body>
    </html>
  );
}
