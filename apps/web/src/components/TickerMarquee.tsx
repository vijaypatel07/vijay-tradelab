"use client";

import React from "react";
import { formatINR, toNum } from "@/lib/format";
import { cn } from "@/lib/cn";
import type { MarketIndexSnapshot, QuoteSnapshot } from "@/types/api";

interface TickerMarqueeProps {
  indices: MarketIndexSnapshot[];
  movers: QuoteSnapshot[];
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE") => void;
}

interface TickerChip {
  key: string;
  label: string;
  price: number;
  changePct: number;
  isIndex: boolean;
  exchange: "NSE" | "BSE";
  symbol: string;
}

export function TickerMarquee({
  indices,
  movers,
  onSelectSymbol,
}: TickerMarqueeProps) {
  const chips: TickerChip[] = [
    ...indices
      .filter((i) => i.available && i.last_price !== null && i.last_price !== undefined)
      .map((i) => ({
        key: `idx-${i.symbol}`,
        label: i.name.replace(/^NIFTY\s*/i, "NIFTY "),
        price: toNum(i.last_price),
        changePct: toNum(i.change_pct),
        isIndex: true,
        exchange: i.exchange,
        symbol: i.symbol,
      })),
    ...movers.slice(0, 10).map((m) => ({
      key: `stk-${m.symbol}`,
      label: m.symbol,
      price: toNum(m.last_price),
      changePct: toNum(m.change_pct),
      isIndex: false,
      exchange: m.exchange,
      symbol: m.symbol,
    })),
  ];

  if (chips.length === 0) return null;

  const doubled = [...chips, ...chips];

  return (
    <div
      className="vtl-marquee-wrap -mx-4 overflow-hidden border-y border-subtle bg-surface/90 backdrop-blur-sm sm:-mx-6 lg:-mx-8"
      aria-label="Live stock and index ticker"
    >
      <div className="vtl-marquee-track py-2">
        {doubled.map((chip, idx) => {
          const up = chip.changePct >= 0;
          return (
            <button
              key={`${chip.key}-${idx}`}
              type="button"
              onClick={() =>
                !chip.isIndex && onSelectSymbol?.(chip.symbol, chip.exchange)
              }
              className={cn(
                "mx-1.5 inline-flex shrink-0 items-center gap-2 rounded-full border border-subtle/80 bg-elevated/70 px-3 py-1 text-[11px] transition",
                !chip.isIndex && "cursor-pointer hover:border-brand/50 hover:bg-surface"
              )}
            >
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  chip.isIndex ? "bg-brand" : up ? "bg-bull" : "bg-bear"
                )}
              />
              <span className="font-mono font-bold text-ink-primary">
                {chip.label}
              </span>
              <span className="font-mono text-ink-secondary">
                {formatINR(chip.price, { decimals: 2 })}
              </span>
              <span
                className={cn(
                  "font-mono font-bold",
                  up ? "text-bull" : "text-bear"
                )}
              >
                {up ? "+" : "−"}
                {Math.abs(chip.changePct).toFixed(2)}%
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
