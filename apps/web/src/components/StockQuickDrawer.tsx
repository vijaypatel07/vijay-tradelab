"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import {
  Calculator,
  CandlestickChart,
  LineChart,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";
import { MiniSparkline } from "@/components/MiniSparkline";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type { Sp1ScreenerHit } from "@/types/api";

export interface QuickDrawerStock {
  symbol: string;
  exchange: "NSE" | "BSE";
  companyName?: string;
  sector?: string;
  lastPrice?: number;
  changePct?: number;
  hit?: Sp1ScreenerHit;
}

interface StockQuickDrawerProps {
  stock: QuickDrawerStock | null;
  onClose: () => void;
  onUseInCalculator?: (stock: QuickDrawerStock) => void;
}

export function StockQuickDrawer({
  stock,
  onClose,
  onUseInCalculator,
}: StockQuickDrawerProps) {
  useEffect(() => {
    if (!stock) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [stock, onClose]);

  if (!stock) return null;

  const hit = stock.hit;
  const price = stock.lastPrice ?? hit?.last_price ?? 0;
  const chgPct = stock.changePct ?? 0;
  const up = chgPct >= 0;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label={`${stock.symbol} quick stock view`}
    >
      <div
        className="modal-backdrop absolute inset-0"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside className="vtl-drawer-panel relative z-10 flex h-full w-full max-w-md flex-col border-l border-subtle bg-surface shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 border-b border-subtle px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-mono text-lg font-extrabold text-ink-primary">
                {stock.symbol}
              </span>
              <span className="rounded-md border border-subtle bg-elevated px-1.5 py-0.5 font-mono text-[10px] font-bold text-ink-muted">
                {stock.exchange}
              </span>
              {hit && (
                <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-bold text-bull">
                  {hit.primary_horizon}
                </span>
              )}
            </div>
            <div className="mt-0.5 truncate text-xs text-ink-muted">
              {stock.companyName || hit?.company_name || stock.symbol}
              {(stock.sector || hit?.industry) ? ` · ${stock.sector || hit?.industry}` : ""}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close drawer"
            className="rounded-lg border border-subtle bg-elevated p-1.5 text-ink-secondary transition hover:border-brand/50 hover:text-ink-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-4">
          {/* Price + sparkline */}
          <div className="flex items-center justify-between gap-3 rounded-xl border border-subtle bg-elevated/60 p-4">
            <div>
              <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                Latest Price
              </div>
              <div className="mt-1 font-mono text-2xl font-extrabold text-ink-primary">
                {price > 0 ? formatINR(price) : "—"}
              </div>
              {stock.changePct !== undefined && (
                <div
                  className={cn(
                    "mt-0.5 font-mono text-xs font-bold",
                    up ? "text-bull" : "text-bear"
                  )}
                >
                  {up ? "+" : "−"}
                  {Math.abs(chgPct).toFixed(2)}% today
                </div>
              )}
            </div>
            <MiniSparkline
              changePct={chgPct || (hit?.rs_vs_nifty_50d_pct ?? 2)}
              seed={stock.symbol}
              width={110}
              height={40}
            />
          </div>

          {/* S&P1 Trade Plan (when available) */}
          {hit && (
            <div className="space-y-2.5 rounded-xl border border-subtle bg-elevated/40 p-4">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-extrabold text-ink-primary">
                  <Sparkles className="h-3.5 w-3.5 text-brand" />
                  S&amp;P1 Swing / Positional Plan
                </span>
                <span className="font-mono text-xs font-bold text-bull">
                  Score {hit.best_score.toFixed(1)}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded-lg border border-subtle bg-surface p-2.5">
                  <div className="text-[10px] text-ink-muted">Entry Zone</div>
                  <div className="mt-0.5 font-mono font-bold text-ink-primary">
                    {hit.entry_low.toFixed(1)}–{hit.entry_high.toFixed(1)}
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-surface p-2.5">
                  <div className="text-[10px] text-ink-muted">Stop-Loss</div>
                  <div className="mt-0.5 font-mono font-bold text-bear">
                    {formatINR(hit.stop_loss)}
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-surface p-2.5">
                  <div className="text-[10px] text-ink-muted">Target 1</div>
                  <div className="mt-0.5 font-mono font-bold text-bull">
                    {formatINR(hit.target_1)}
                  </div>
                </div>
                <div className="rounded-lg border border-subtle bg-surface p-2.5">
                  <div className="text-[10px] text-ink-muted">Risk : Reward</div>
                  <div className="mt-0.5 font-mono font-bold text-ink-primary">
                    1 : {hit.risk_reward.toFixed(2)}
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap gap-2 pt-1 text-[10px] font-mono text-ink-muted">
                {hit.rel_volume !== null && hit.rel_volume !== undefined && (
                  <span>Vol surge: {hit.rel_volume.toFixed(2)}×</span>
                )}
                {hit.rs_vs_nifty_50d_pct !== null &&
                  hit.rs_vs_nifty_50d_pct !== undefined && (
                    <span>
                      RS 50d: {hit.rs_vs_nifty_50d_pct >= 0 ? "+" : ""}
                      {hit.rs_vs_nifty_50d_pct.toFixed(1)}%
                    </span>
                  )}
              </div>
            </div>
          )}

          {/* Quick Actions */}
          <div className="grid grid-cols-2 gap-2.5">
            <Link
              href={`/chart?symbol=${encodeURIComponent(stock.symbol)}&exchange=${stock.exchange}`}
              className="flex items-center justify-center gap-1.5 rounded-xl bg-brand px-3 py-2.5 text-xs font-bold text-white transition hover:bg-[#175BB5]"
            >
              <LineChart className="h-3.5 w-3.5" />
              Open Chart
            </Link>
            <Link
              href={`/desk?symbol=${encodeURIComponent(stock.symbol)}&exchange=${stock.exchange}`}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-subtle bg-elevated px-3 py-2.5 text-xs font-bold text-ink-primary transition hover:border-brand/50 hover:text-brand"
            >
              <CandlestickChart className="h-3.5 w-3.5" />
              Paper Trade
            </Link>
            <Link
              href={`/sp1?symbol=${encodeURIComponent(stock.symbol)}&exchange=${stock.exchange}`}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-subtle bg-elevated px-3 py-2.5 text-xs font-semibold text-ink-secondary transition hover:border-brand/50 hover:text-brand"
            >
              <Sparkles className="h-3.5 w-3.5" />
              S&amp;P1 Report
            </Link>
            <Link
              href={`/sp2?symbol=${encodeURIComponent(stock.symbol)}&exchange=${stock.exchange}`}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-subtle bg-elevated px-3 py-2.5 text-xs font-semibold text-ink-secondary transition hover:border-brand/50 hover:text-brand"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              S&amp;P2 Signal
            </Link>
          </div>

          {hit && onUseInCalculator && (
            <button
              type="button"
              onClick={() => {
                onUseInCalculator(stock);
                onClose();
              }}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-brand/40 bg-brand/10 px-4 py-2.5 text-xs font-bold text-brand transition hover:bg-brand/15"
            >
              <Calculator className="h-4 w-4" />
              Calculate Position Size for {stock.symbol}
            </button>
          )}
        </div>

        <div className="border-t border-subtle px-5 py-3 text-[10px] text-ink-muted">
          Stocks only · Swing &amp; Positional research tool. Educational information, not investment advice.
        </div>
      </aside>
    </div>
  );
}
