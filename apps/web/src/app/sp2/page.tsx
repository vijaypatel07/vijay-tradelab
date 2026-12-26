"use client";

import React, { Suspense } from "react";
import { CheckCircle2, ShieldCheck } from "lucide-react";
import { StrategyWorkspacePage } from "@/components/StrategyWorkspacePage";

export default function Sp2Page() {
  return (
    <div className="space-y-4">
      <div className="ph-card">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-sky-500/15 text-sky-600 dark:text-sky-300">
            <ShieldCheck className="h-4 w-4" />
          </span>
          <div>
            <div className="text-sm font-extrabold text-ink-primary">
              Positional · weeks to months
            </div>
            <div className="text-[11px] text-ink-muted">
              Trend &amp; relative strength leadership
            </div>
          </div>
        </div>
        <ul className="mt-3 grid gap-2 text-xs text-ink-secondary md:grid-cols-3">
          <li className="flex gap-2">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" />
            Price above EMA50 and EMA200; 50-day relative strength vs Nifty.
          </li>
          <li className="flex gap-2">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" />
            Wider ATR-based stop below the 50-day EMA or structure low.
          </li>
          <li className="flex gap-2">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" />
            Targets at the 52-week high and beyond with a 1:3 base risk-reward.
          </li>
        </ul>
      </div>

      <Suspense
        fallback={
          <div className="panel p-8 text-center text-xs text-ink-muted">
            Loading S&amp;P2 — Swing &amp; Positional Signals...
          </div>
        }
      >
        <StrategyWorkspacePage variant="sp2" />
      </Suspense>
    </div>
  );
}
