"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, CandlestickChart, FlaskConical, Sparkles } from "lucide-react";

const HIGHLIGHTS = [
  {
    href: "/backtest",
    badge: "FREE",
    title: "Unlimited Backtesting",
    sub: "Years of NSE data, costs & slippage included",
    icon: FlaskConical,
  },
  {
    href: "/sp1",
    badge: "FREE",
    title: "S&P1 & S&P2 Screeners",
    sub: "Swing & positional BUY setups on daily bars",
    icon: Sparkles,
  },
  {
    href: "/desk",
    badge: "FREE",
    title: "Unlimited Paper Trading",
    sub: "Practise with ₹5,00,000 virtual cash, zero risk",
    icon: CandlestickChart,
  },
];

export function DashboardHighlights() {
  return (
    <section className="grid items-stretch gap-3 md:grid-cols-3" aria-label="Free trading tools highlights">
      {HIGHLIGHTS.map((item) => {
        const Icon = item.icon;
        return (
          <Link
            key={item.href}
            href={item.href}
            className="group relative flex h-full items-center gap-3.5 overflow-hidden rounded-2xl border border-subtle bg-gradient-to-r from-[#1c2330] via-[#1b2230] to-[#1d2838] px-4 py-3.5 transition hover:border-sky-400/50 hover:shadow-[0_0_24px_rgba(56,189,248,0.12)] [.light_&]:from-[#eef6ff] [.light_&]:via-[#f4f8ff] [.light_&]:to-[#e9f5ff]"
          >
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-sky-400 to-cyan-600 text-white shadow-[0_0_18px_rgba(56,189,248,0.35)]">
              <Icon className="h-5 w-5" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="font-mono text-[9.5px] font-bold uppercase tracking-[0.12em] text-cyan-500 dark:text-cyan-400">
                {item.badge} · SWING &amp; POSITIONAL
              </div>
              <div className="truncate text-sm font-extrabold text-ink-primary">
                {item.title}
              </div>
              <div className="truncate text-[11px] text-ink-muted">{item.sub}</div>
            </div>
            <ArrowRight className="h-4 w-4 shrink-0 text-ink-muted transition group-hover:translate-x-0.5 group-hover:text-cyan-400" />
          </Link>
        );
      })}
    </section>
  );
}
