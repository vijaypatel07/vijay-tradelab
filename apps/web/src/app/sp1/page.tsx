"use client";

import React, { Suspense } from "react";
import { CheckCircle2, Clock } from "lucide-react";
import { Sp1ScreenerPanel } from "@/components/Sp1ScreenerPanel";

export default function Sp1Page() {
  return (
    <div className="space-y-4">
      <div className="ph-card">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-amber-500/15 text-warn">
            <Clock className="h-4 w-4" />
          </span>
          <div>
            <div className="text-sm font-extrabold text-ink-primary">
              Swing · 2–15 sessions
            </div>
            <div className="text-[11px] text-ink-muted">
              Momentum with a tight risk plan
            </div>
          </div>
        </div>
        <ul className="mt-3 grid gap-2 text-xs text-ink-secondary md:grid-cols-3">
          <li className="flex gap-2">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" />
            Price above EMA20 / EMA50 with bullish Supertrend.
          </li>
          <li className="flex gap-2">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" />
            RSI(14) typically healthy between 55 and 70; MACD supportive.
          </li>
          <li className="flex gap-2">
            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" />
            Entry near EMA20 or a shallow pullback, stop below the setup low.
          </li>
        </ul>
      </div>

      <Suspense
        fallback={
          <div className="panel p-8 text-center text-xs text-ink-muted">
            Loading S&amp;P1 · AI Stock Analyst Screener...
          </div>
        }
      >
        <Sp1ScreenerPanel />
      </Suspense>
    </div>
  );
}
