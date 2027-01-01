"use client";

import React, { Suspense, useState } from "react";
import { CheckCircle2, Clock } from "lucide-react";
import { DeliveryScannerPanel } from "@/components/DeliveryScannerPanel";
import { HelpTipTrigger } from "@/components/HelpTip";
import { Sp1ScreenerPanel } from "@/components/Sp1ScreenerPanel";
import { StrategyWorkspacePage } from "@/components/StrategyWorkspacePage";
import { cn } from "@/lib/cn";

type ScannerTabId = "sp1" | "sp2" | "delivery";

const SCANNER_TABS: Array<{
  id: ScannerTabId;
  label: string;
  tipTitle: string;
  tipBody: string;
}> = [
  {
    id: "sp1",
    label: "S&P1",
    tipTitle: "S&P1 Quant Formula",
    tipBody:
      "Composite Technical + Stock Mood score (0–100). Evaluates Close vs EMA20/EMA50/EMA200, bullish Supertrend, RSI(14) healthy band (55–70), MACD alignment, volume surge vs 20D avg, and 50D relative strength vs Nifty. BUY threshold: score ≥ 70 with ATR/swing-low stop loss and 1:3 R:R target.",
  },
  {
    id: "sp2",
    label: "S&P2",
    tipTitle: "S&P2 Quant Formula",
    tipBody:
      "Rule-based Swing & Positional signal engine. Trend filter: Close > EMA50 > EMA200 with positive 50D RS vs Nifty. Triggers on shallow EMA20/50 pullbacks or range breakouts, sized with wider ATR(14) stop loss below structure low and targets at 52W high / extension (1:3 base R:R).",
  },
  {
    id: "delivery",
    label: "%Delivery",
    tipTitle: "%Delivery Quant Formula",
    tipBody:
      "Volume-weighted Delivery % = (Σ DELIV_QTY / Σ TTL_TRD_QNTY) × 100 across Daily (1D), Weekly (5D), and Monthly (20D) sessions. Intraday Vol = Total Vol − Delivery Vol. Delivery Value (₹ Cr) = (DELIV_QTY × Close) / 1e7. Relative Surge = Current Deliv % ÷ 20D Avg Deliv %. Accumulation = Price ↑ + High Deliv % + Vol Spike.",
  },
];

export default function Sp1Page() {
  const [activeTab, setActiveTab] = useState<ScannerTabId>("sp1");

  return (
    <div className="space-y-4">
      {/* Unified Scanner Top Tabs with Formula Help Tooltips */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-subtle bg-surface px-3 py-2">
        <div
          role="tablist"
          aria-label="Scanner modes"
          className="flex flex-wrap items-center gap-1.5"
        >
          {SCANNER_TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <div key={tab.id} className="inline-flex items-center gap-0.5">
                <button
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setActiveTab(tab.id)}
                  className={cn(
                    "rounded-md px-3 py-1.5 text-xs font-bold transition",
                    active
                      ? "bg-brand text-white"
                      : "text-ink-secondary hover:bg-elevated hover:text-ink-primary"
                  )}
                >
                  {tab.label}
                </button>
                <HelpTipTrigger
                  title={tab.tipTitle}
                  body={tab.tipBody}
                  ariaLabel={`About ${tab.label} formula`}
                />
              </div>
            );
          })}
        </div>
        <span className="text-[11px] text-ink-muted">
          Hover ⓘ next to each tab for its quant formula
        </span>
      </div>

      {activeTab === "sp1" && (
        <>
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
        </>
      )}

      {activeTab === "sp2" && (
        <Suspense
          fallback={
            <div className="panel p-8 text-center text-xs text-ink-muted">
              Loading S&amp;P2 — Swing &amp; Positional Signals...
            </div>
          }
        >
          <StrategyWorkspacePage variant="sp2" />
        </Suspense>
      )}

      {activeTab === "delivery" && <DeliveryScannerPanel />}
    </div>
  );
}
