"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { LineChart, Search, ShieldCheck, Sparkles } from "lucide-react";
import { StockAIReport } from "@/components/StockAIReport";
import { StockMetricsBadges } from "@/components/StockMetricsBadges";
import { StockSignalCard } from "@/components/StockSignalCard";
import { cn } from "@/lib/cn";
import type { Exchange } from "@/types/api";

interface StrategyWorkspacePageProps {
  variant: "sp1" | "sp2";
}

export function StrategyWorkspacePage({ variant }: StrategyWorkspacePageProps) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlSymbol = (searchParams.get("symbol") || "RELIANCE").trim().toUpperCase();
  const urlExchange: Exchange = searchParams.get("exchange") === "BSE" ? "BSE" : "NSE";

  const [symbol, setSymbol] = useState<string>(urlSymbol);
  const [exchange, setExchange] = useState<Exchange>(urlExchange);
  const [draftSymbol, setDraftSymbol] = useState<string>(urlSymbol);

  useEffect(() => {
    setSymbol(urlSymbol);
    setDraftSymbol(urlSymbol);
    setExchange(urlExchange);
  }, [urlSymbol, urlExchange]);

  function applySelection(nextSym: string, nextExch: Exchange) {
    const clean = nextSym.trim().toUpperCase().replace(/\.(NS|BO)$/i, "");
    if (!clean) return;
    setSymbol(clean);
    setDraftSymbol(clean);
    setExchange(nextExch);
    router.replace(`/${variant}?symbol=${encodeURIComponent(clean)}&exchange=${nextExch}`, {
      scroll: false,
    });
  }

  const isSp1 = variant === "sp1";
  const otherVariant = isSp1 ? "sp2" : "sp1";

  return (
    <div className="space-y-3">
      <div className="ph-card p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <span className="ph-kicker">Swing &amp; Positional · NSE</span>
            <div className="mt-1 flex items-center gap-2">
              {isSp1 ? (
                <Sparkles className="h-4 w-4 text-brand" />
              ) : (
                <ShieldCheck className="h-4 w-4 text-brand" />
              )}
              <h1 className="text-lg font-extrabold tracking-tight text-ink-primary">
                {isSp1
                  ? "S&P1 — AI Stock Analyst (Swing & Positional)"
                  : "S&P2 — Swing & Positional Signals"}
              </h1>
            </div>
            <p className="mt-0.5 text-xs text-ink-muted">
              {isSp1
                ? "Multi-factor AI research report with swing & positional suggestions for the selected stock."
                : "Deterministic rule-checklist engine with regime gate, trade plan, backtest stats & downgrade-only context."}
            </p>
            <div className="mt-2">
              <StockMetricsBadges symbol={symbol} />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                applySelection(draftSymbol, exchange);
              }}
              className="flex items-center gap-1.5"
            >
              <div className="relative">
                <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
                <input
                  type="text"
                  value={draftSymbol}
                  onChange={(e) => setDraftSymbol(e.target.value.toUpperCase())}
                  placeholder="Symbol (e.g. TCS)"
                  aria-label="Stock symbol"
                  className="input-terminal w-36 py-1 pl-7 pr-2 font-mono text-xs"
                />
              </div>
              <select
                aria-label="Exchange"
                value={exchange}
                onChange={(e) => applySelection(symbol, e.target.value as Exchange)}
                className="input-terminal py-1 pl-2 pr-6 font-mono text-xs"
              >
                <option value="NSE">NSE</option>
                <option value="BSE">BSE</option>
              </select>
              <button
                type="submit"
                className="rounded border border-brand/50 bg-brand/15 px-3 py-1 text-xs font-semibold text-brand hover:bg-brand/25"
              >
                Analyze
              </button>
            </form>

            <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px] font-semibold">
              <Link
                href={`/sp1?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}`}
                className={cn(
                  "rounded px-2.5 py-1 transition",
                  isSp1
                    ? "bg-brand text-white"
                    : "text-ink-secondary hover:text-ink-primary"
                )}
              >
                S&amp;P1
              </Link>
              <Link
                href={`/sp2?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}`}
                className={cn(
                  "rounded px-2.5 py-1 transition",
                  !isSp1
                    ? "bg-brand text-white"
                    : "text-ink-secondary hover:text-ink-primary"
                )}
              >
                S&amp;P2
              </Link>
            </div>

            <Link
              href={`/chart?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}&strategy=${variant}`}
              className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 text-xs font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
            >
              <LineChart className="h-3.5 w-3.5" />
              Open Chart
            </Link>
            <Link
              href={`/tools/position-size?symbol=${encodeURIComponent(symbol)}`}
              className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 text-xs font-medium text-ink-secondary hover:border-brand/50 hover:text-brand"
            >
              Size Position
            </Link>
            <Link
              href={`/${otherVariant}?symbol=${encodeURIComponent(symbol)}&exchange=${exchange}`}
              className="sr-only"
            >
              Switch strategy
            </Link>
          </div>
        </div>
      </div>

      {isSp1 ? (
        <StockAIReport symbol={symbol} exchange={exchange} />
      ) : (
        <StockSignalCard symbol={symbol} exchange={exchange} />
      )}
    </div>
  );
}
