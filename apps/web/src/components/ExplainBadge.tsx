"use client";

import React, { useEffect, useRef, useState } from "react";
import { HelpCircle, X } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { cn } from "@/lib/cn";

export type ExplainTopicKey =
  | "sharpe"
  | "sortino"
  | "profit_factor"
  | "expectancy"
  | "max_drawdown"
  | "look_ahead"
  | "survivorship"
  | "stt"
  | "cnc_mis"
  | "r_multiple"
  | "oos"
  | "slippage"
  | "idempotency"
  | "daily_loss_guard"
  | "rel_volume"
  | "rsi"
  | "ema"
  | "risk_sizing"
  | "partial_fill"
  | "grounded_ai"
  | "net_equity"
  | "realized_unrealized";

const EXPLAIN_LIBRARY: Record<
  ExplainTopicKey,
  { title: string; summary: string; formula?: string }
> = {
  sharpe: {
    title: "Sharpe Ratio",
    summary:
      "Measures risk-adjusted return per unit of total volatility. Above 1.0 is decent; above 2.0 is strong.",
    formula: "(Mean Return - Risk-Free Rate) / Return Std Dev",
  },
  sortino: {
    title: "Sortino Ratio",
    summary:
      "Like Sharpe, but penalizes ONLY downside volatility (losses), ignoring upside swings.",
    formula: "(Mean Return - Target) / Downside Deviation",
  },
  profit_factor: {
    title: "Profit Factor",
    summary:
      "Gross profit from winning trades divided by gross loss from losing trades. Below 1.0 loses money; > 1.5 shows solid edge.",
    formula: "Sum(Winning Trades) / |Sum(Losing Trades)|",
  },
  expectancy: {
    title: "Trade Expectancy (₹)",
    summary:
      "Average net rupee profit or loss expected per trade after brokerage, STT, and slippage.",
    formula: "(Win% × Avg Win) - (Loss% × Avg Loss)",
  },
  max_drawdown: {
    title: "Max Drawdown",
    summary:
      "Worst peak-to-trough equity drop experienced. Shows the psychological and capital pain of a strategy.",
    formula: "Min((Equity_t - Peak_Equity) / Peak_Equity)",
  },
  look_ahead: {
    title: "Look-Ahead Bias Prevention",
    summary:
      "Signals computed on candle t execute strictly at candle t+1 Open—never peeking at future highs/lows or close prices.",
  },
  survivorship: {
    title: "Survivorship Bias Caveat",
    summary:
      "Testing only today's surviving NIFTY stocks ignores companies that later delisted or crashed, slightly inflating historical results.",
  },
  stt: {
    title: "STT & Indian Statutory Taxes",
    summary:
      "Securities Transaction Tax (0.1% CNC buy+sell, 0.025% MIS sell-only), NSE exchange fee, SEBI turnover fee, stamp duty, and 18% GST.",
  },
  cnc_mis: {
    title: "CNC (Delivery) vs MIS (Intraday)",
    summary:
      "CNC simulates multi-day investing (0 discount brokerage, higher STT). MIS simulates intraday trading (min ₹20 or 0.03% brokerage, lower STT).",
  },
  r_multiple: {
    title: "R-Multiple",
    summary:
      "Expresses profit or loss as a multiple of your initial planned risk (1R). A +2.5R win means you earned 2.5× your stop-loss risk.",
    formula: "Net P&L / Initial Planned Risk (₹)",
  },
  oos: {
    title: "Out-of-Sample (OOS) Split",
    summary:
      "First ~70% of bars are In-Sample; final ~30% are unseen Out-of-Sample bars to test whether a strategy holds up without overfitting.",
  },
  slippage: {
    title: "Slippage (bps)",
    summary:
      "Realistic bid-ask spread & market-impact cost (1 bps = 0.01%). Buys fill slightly higher and sells slightly lower than last price.",
  },
  idempotency: {
    title: "Idempotency Key",
    summary:
      "Unique client UUID attached to each order so double-clicks or network retries never duplicate your trade.",
  },
  daily_loss_guard: {
    title: "Daily Loss Risk Guard",
    summary:
      "Automatic circuit breaker warning when today's realized losses exceed your portfolio's daily % limit.",
  },
  rel_volume: {
    title: "Relative Volume (RVOL)",
    summary:
      "Current bar volume divided by 20-bar average volume. Above 1.5× indicates institutional participation.",
  },
  rsi: {
    title: "RSI (14)",
    summary:
      "Momentum oscillator (0–100). Below 30–35 often signals oversold conditions; above 70 indicates overbought stretch.",
  },
  ema: {
    title: "EMA 20 & EMA 50",
    summary:
      "Exponential Moving Averages reacting faster to recent prices. Price > EMA20 > EMA50 signals a structured uptrend.",
  },
  risk_sizing: {
    title: "Risk-Based Position Sizing",
    summary:
      "Calculates exact share count so hitting your Stop Loss loses at most your chosen % of total portfolio equity.",
    formula: "Shares = floor((Equity × Risk%) / |Entry - Stop Loss|)",
  },
  partial_fill: {
    title: "Partial Fill Simulator",
    summary:
      "Simulates illiquid or large orders filling only X% immediately while the remainder stays resting as a PARTIAL order.",
  },
  grounded_ai: {
    title: "Read-Only Grounded AI",
    summary:
      "Analyzes strictly your real PostgreSQL/SQLite order IDs, journal entries, and backtests—never inventing fake numbers or trading advice.",
  },
  net_equity: {
    title: "Total Net Equity",
    summary:
      "Your current Available Cash Balance plus live mark-to-market value of all open share holdings.",
    formula: "Net Equity = Cash Balance + Open Holdings Market Value",
  },
  realized_unrealized: {
    title: "Realized vs Unrealized P&L",
    summary:
      "Realized P&L is locked profit/loss from closed sells after statutory fees. Unrealized P&L fluctuates with CMP on open holdings.",
  },
};

export function ExplainBadge({
  topic,
  customTitle,
  customText,
  forceShow = false,
  className,
}: {
  topic: ExplainTopicKey;
  customTitle?: string;
  customText?: string;
  forceShow?: boolean;
  className?: string;
}) {
  const { explainMode } = useWorkspace();
  const [open, setOpen] = useState(false);
  const [align, setAlign] = useState<"center" | "left" | "right">("center");
  const [dropBelow, setDropBelow] = useState(false);
  const wrapperRef = useRef<HTMLSpanElement | null>(null);

  useEffect(() => {
    if (!open) return;
    if (wrapperRef.current && typeof window !== "undefined") {
      const rect = wrapperRef.current.getBoundingClientRect();
      if (rect.left < 150) setAlign("left");
      else if (window.innerWidth - rect.right < 150) setAlign("right");
      else setAlign("center");
      setDropBelow(rect.top < 170);
    }
    function onDoc(e: MouseEvent) {
      if (!wrapperRef.current?.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onDoc);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!explainMode && !forceShow) return null;

  const entry = EXPLAIN_LIBRARY[topic];
  const title = customTitle ?? entry.title;
  const summary = customText ?? entry.summary;

  return (
    <span
      ref={wrapperRef}
      onMouseLeave={() => setOpen(false)}
      className={cn("relative inline-flex items-center align-middle", className)}
    >
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
        onMouseEnter={() => setOpen(true)}
        aria-label={`Explain ${title}`}
        aria-expanded={open}
        className="ml-1 inline-flex h-4 w-4 items-center justify-center rounded-full border border-brand/40 bg-brand/10 text-brand transition hover:bg-brand/20"
      >
        <HelpCircle className="h-3 w-3" />
      </button>

      {open && (
        <div
          role="tooltip"
          onClick={(e) => e.stopPropagation()}
          className={cn(
            "absolute z-50 w-64 max-w-[85vw] rounded-lg border border-subtle bg-elevated p-2.5 text-left text-xs shadow-xl",
            dropBelow ? "top-full mt-2" : "bottom-full mb-2",
            align === "left"
              ? "left-0"
              : align === "right"
                ? "right-0"
                : "left-1/2 -translate-x-1/2"
          )}
        >
          <div className="mb-1 flex items-center justify-between gap-2">
            <span className="font-semibold text-ink-primary">{title}</span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-ink-muted hover:text-ink-primary"
              aria-label="Close tooltip"
            >
              <X className="h-3 w-3" />
            </button>
          </div>
          <p className="leading-relaxed text-ink-secondary">{summary}</p>
          {entry.formula && (
            <div className="mt-1.5 rounded bg-canvas/80 px-2 py-1 font-mono text-[10px] text-brand">
              {entry.formula}
            </div>
          )}
        </div>
      )}
    </span>
  );
}
