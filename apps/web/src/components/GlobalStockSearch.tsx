"use client";

import React, { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowUpRight, Clock, Search, TrendingUp, X } from "lucide-react";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { SymbolSearchItem } from "@/types/api";

const RECENT_KEY = "vtl_recent_searched_symbols_v1";

const POPULAR_PICKS: SymbolSearchItem[] = [
  { symbol: "^NSEI", exchange: "NSE", company_name: "NIFTY 50 Index", sector: "Index", index_universe: "Index" },
  { symbol: "RELIANCE", exchange: "NSE", company_name: "Reliance Industries Ltd.", sector: "Energy", index_universe: "NIFTY 50" },
  { symbol: "TCS", exchange: "NSE", company_name: "Tata Consultancy Services Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "HDFCBANK", exchange: "NSE", company_name: "HDFC Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "INFY", exchange: "NSE", company_name: "Infosys Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "ICICIBANK", exchange: "NSE", company_name: "ICICI Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "SBIN", exchange: "NSE", company_name: "State Bank of India", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "TATAMOTORS", exchange: "NSE", company_name: "Tata Motors Ltd.", sector: "Auto", index_universe: "NIFTY 50" },
];

export function GlobalStockSearch({
  onSelectSymbol,
  placeholder = "Search NSE/BSE stocks or indices (Ctrl+K)...",
  compactMobile = false,
}: {
  onSelectSymbol?: (symbol: string, exchange?: string) => void;
  placeholder?: string;
  compactMobile?: boolean;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SymbolSearchItem[]>(POPULAR_PICKS);
  const [recentSymbols, setRecentSymbols] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [highlightIdx, setHighlightIdx] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const saved = window.localStorage.getItem(RECENT_KEY);
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed)) {
          setRecentSymbols(parsed.slice(0, 6).map(String));
        }
      }
    } catch {
      /* ignore malformed local cache */
    }
  }, []);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const inInput =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);

      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen(true);
        setTimeout(() => inputRef.current?.focus(), 20);
      } else if (!inInput && e.key === "/") {
        e.preventDefault();
        setOpen(true);
        setTimeout(() => inputRef.current?.focus(), 20);
      } else if (e.key === "Escape" && open) {
        setOpen(false);
        inputRef.current?.blur();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  useEffect(() => {
    function onDocClick(e: MouseEvent) {
      if (!containerRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  useEffect(() => {
    if (!open) return;
    const trimmed = query.trim();
    if (!trimmed) {
      setResults(POPULAR_PICKS);
      setHighlightIdx(0);
      setLoading(false);
      return;
    }

    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const items = await quantApi.searchSymbols(trimmed, "NSE", 20, false);
        if (!cancelled) {
          setResults(items);
          setHighlightIdx(0);
        }
      } catch {
        if (!cancelled) {
          const upper = trimmed.toUpperCase();
          setResults(
            POPULAR_PICKS.filter(
              (p) =>
                p.symbol.includes(upper) ||
                p.company_name.toUpperCase().includes(upper)
            )
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 150);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, open]);

  function handleSelect(item: SymbolSearchItem) {
    const sym = item.symbol.toUpperCase();
    const nextRecent = [sym, ...recentSymbols.filter((s) => s !== sym)].slice(0, 6);
    setRecentSymbols(nextRecent);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(RECENT_KEY, JSON.stringify(nextRecent));
      } catch {
        /* ignore quota errors */
      }
    }
    setOpen(false);
    setQuery("");
    if (onSelectSymbol) {
      onSelectSymbol(sym, item.exchange);
    } else {
      router.push(`/desk?symbol=${encodeURIComponent(sym)}`);
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!open || results.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlightIdx((i) => Math.min(results.length - 1, i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlightIdx((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const chosen = results[highlightIdx];
      if (chosen) {
        handleSelect(chosen);
      } else if (query.trim()) {
        handleSelect({
          symbol: query.trim().toUpperCase(),
          exchange: "NSE",
          company_name: query.trim().toUpperCase(),
          sector: "Equity",
        });
      }
    }
  }

  return (
    <div ref={containerRef} className={cn("relative", compactMobile ? "w-full" : "w-full max-w-md")}>
      <div className="relative flex items-center">
        <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-ink-muted" />
        <input
          ref={inputRef}
          type="text"
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            if (!open) setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          aria-label="Global stock and index search"
          className="input-terminal h-8 w-full pl-8 pr-12 text-xs placeholder:text-ink-muted"
        />
        {query ? (
          <button
            type="button"
            onClick={() => {
              setQuery("");
              inputRef.current?.focus();
            }}
            aria-label="Clear search"
            className="absolute right-2 rounded p-0.5 text-ink-muted hover:text-ink-primary"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        ) : (
          <kbd className="pointer-events-none absolute right-2 hidden rounded border border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[9px] text-ink-muted sm:inline-block">
            Ctrl K
          </kbd>
        )}
      </div>

      {open && (
        <div className="absolute left-0 right-0 top-9 z-50 max-h-[400px] overflow-y-auto rounded-lg border border-subtle bg-surface shadow-2xl">
          {!query.trim() && recentSymbols.length > 0 && (
            <div className="border-b border-subtle px-3 py-2">
              <div className="mb-1.5 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                <Clock className="h-3 w-3" /> Recent Charts
              </div>
              <div className="flex flex-wrap gap-1.5">
                {recentSymbols.map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    onClick={() =>
                      handleSelect({
                        symbol: sym,
                        exchange: "NSE",
                        company_name: sym,
                        sector: "",
                      })
                    }
                    className="rounded border border-subtle bg-elevated px-2 py-0.5 font-mono text-[11px] font-medium text-ink-primary hover:border-brand/50 hover:text-brand"
                  >
                    {sym}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="px-2 py-1.5">
            <div className="mb-1 flex items-center justify-between px-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              <span className="flex items-center gap-1">
                <TrendingUp className="h-3 w-3 text-brand" />
                {query.trim() ? `Matches (${results.length})` : "Popular NSE Stocks & Indices"}
              </span>
              {loading && <span className="text-[10px] text-brand">Searching...</span>}
            </div>

            {results.length === 0 ? (
              <div className="px-3 py-4 text-center text-xs text-ink-muted">
                No catalog match for &ldquo;{query.trim()}&rdquo;. Press Enter to open{" "}
                <span className="font-mono text-ink-primary">{query.trim().toUpperCase()}</span> directly via Yahoo Finance.
              </div>
            ) : (
              <ul className="space-y-0.5">
                {results.map((item, idx) => (
                  <li key={`${item.symbol}-${item.exchange}`}>
                    <button
                      type="button"
                      onClick={() => handleSelect(item)}
                      onMouseEnter={() => setHighlightIdx(idx)}
                      className={cn(
                        "flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-2 text-left transition",
                        idx === highlightIdx
                          ? "bg-brand/15 text-ink-primary"
                          : "hover:bg-elevated/80 text-ink-secondary"
                      )}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1.5">
                          <span className="font-mono text-xs font-bold text-ink-primary">
                            {item.symbol}
                          </span>
                          <span className="rounded bg-elevated px-1.5 py-0.5 text-[9px] font-medium text-ink-muted">
                            {item.exchange}
                          </span>
                          {item.index_universe && (
                            <span className="hidden rounded border border-subtle px-1.5 py-0.5 text-[9px] text-sky-400 sm:inline-block">
                              {item.index_universe}
                            </span>
                          )}
                        </div>
                        <div className="truncate text-[11px] text-ink-muted">
                          {item.company_name}
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-2">
                        {item.sector && (
                          <span className="hidden text-[10px] text-ink-muted md:inline">
                            {item.sector}
                          </span>
                        )}
                        <ArrowUpRight className="h-3.5 w-3.5 text-brand" />
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
