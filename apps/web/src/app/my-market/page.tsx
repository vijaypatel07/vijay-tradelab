"use client";

import React from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Compass,
  Globe2,
  LayoutGrid,
  LineChart,
  Radar,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

const MARKET_MODULES = [
  {
    href: "/",
    title: "Market Pulse",
    desc: "NIFTY 50, BANKNIFTY, SENSEX, INDIA VIX, Mood Gauge & rule-based Market Stories.",
    icon: Activity,
    status: "Live (Delayed/EOD)",
  },
  {
    href: "/markets",
    title: "Market Overview & Movers",
    desc: "Benchmark indices, liquid NSE gainers & losers, and sector explorer.",
    icon: Globe2,
    status: "Active",
  },
  {
    href: "/treemap",
    title: "Treemap & Heatmap",
    desc: "Sector-grouped stock heatmap across 6 NSE equity universes.",
    icon: LayoutGrid,
    status: "Active",
  },
  {
    href: "/sp1",
    title: "Swing Screener (S&P1)",
    desc: "Multi-universe technical + mood BUY signal screener with trade plans.",
    icon: Sparkles,
    status: "Active",
  },
  {
    href: "/sp2",
    title: "Positional Signals (S&P2)",
    desc: "Deterministic weekly + daily trend checklist with regime gate.",
    icon: ShieldCheck,
    status: "Active",
  },
  {
    href: "/scanner",
    title: "Scanner & Alerts",
    desc: "Custom RSI, EMA20, relative volume & MACD filters with price alerts.",
    icon: Radar,
    status: "Active",
  },
  {
    href: "/chart",
    title: "Interactive Charts",
    desc: "TradingView Lightweight Charts with EMA, SMA, BB, RSI, MACD & markers.",
    icon: LineChart,
    status: "Active",
  },
  {
    href: "/analytics",
    title: "Portfolio Analytics",
    desc: "Win rate, drawdown, equity curve & profit factor across closed paper trades.",
    icon: BarChart3,
    status: "Active",
  },
];

export default function MyMarketPage() {
  return (
    <div className="mx-auto max-w-[1280px] space-y-6">
      <div>
        <div className="ph-kicker flex items-center gap-1.5">
          <Compass className="h-3 w-3 text-brand" />
          Swing &amp; Positional Hub · Zero Intraday / Zero F&amp;O
        </div>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight text-ink-primary">
          My Market
        </h1>
        <p className="mt-1 max-w-2xl text-xs text-ink-muted">
          Connected workspace for NSE market breadth, sector strength, movers, screeners, and signals. FII/DII flows, Global Indices &amp; Macro, News Feed, and Follow the Money drilldown arrive in Milestone 3.
        </p>
      </div>

      <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        {MARKET_MODULES.map((m) => {
          const Icon = m.icon;
          return (
            <Link
              key={m.href}
              href={m.href}
              className="ph-card ph-card-hover flex flex-col justify-between gap-3"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand/10 text-brand">
                    <Icon className="h-4 w-4" />
                  </span>
                  <span className="rounded-full bg-elevated px-2 py-0.5 text-[10px] font-bold text-ink-muted">
                    {m.status}
                  </span>
                </div>
                <h2 className="mt-3 text-sm font-extrabold text-ink-primary">
                  {m.title}
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-ink-secondary">
                  {m.desc}
                </p>
              </div>
              <span className="inline-flex items-center gap-1 text-xs font-bold text-brand">
                Open <ArrowRight className="h-3.5 w-3.5" />
              </span>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
