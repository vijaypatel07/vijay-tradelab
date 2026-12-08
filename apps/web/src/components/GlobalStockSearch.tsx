"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowUpRight,
  CandlestickChart,
  Clock,
  Layers,
  LineChart,
  Search,
  TrendingUp,
  X,
} from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Exchange, SymbolSearchItem } from "@/types/api";

const RECENT_KEY = "vtl_recent_searched_symbols_v1";

const POPULAR_PICKS: SymbolSearchItem[] = [
  { symbol: "^NSEI", exchange: "NSE", company_name: "NIFTY 50 Index", sector: "Index", index_universe: "Index" },
  { symbol: "^NSEBANK", exchange: "NSE", company_name: "NIFTY Bank Index", sector: "Index", index_universe: "Index" },
  { symbol: "RELIANCE", exchange: "NSE", company_name: "Reliance Industries Ltd.", sector: "Energy", index_universe: "NIFTY 50" },
  { symbol: "TCS", exchange: "NSE", company_name: "Tata Consultancy Services Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "HDFCBANK", exchange: "NSE", company_name: "HDFC Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "INFY", exchange: "NSE", company_name: "Infosys Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "ICICIBANK", exchange: "NSE", company_name: "ICICI Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "SBIN", exchange: "NSE", company_name: "State Bank of India", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "TATAMOTORS", exchange: "NSE", company_name: "Tata Motors Ltd.", sector: "Auto", index_universe: "NIFTY 50" },
];

export function GlobalStockSearch({
  variant = "inline",
  onSelectSymbol,
  placeholder = "Search NSE/BSE stocks or indices (Ctrl+K)...",
  compactMobile = false,
  externalOpen,
  onExternalOpenChange,
}: {
  variant?: "palette" | "inline";
  onSelectSymbol?: (symbol: string, exchange?: string) => void;
  placeholder?: string;
  compactMobile?: boolean;
  externalOpen?: boolean;
  onExternalOpenChange?: (open: boolean) => void;
}) {
  const router = useRouter();
  const { preferences } = useWorkspace();
  const listboxId = useId();
  const [internalOpen, setInternalOpen] = useState(false);
  const open = externalOpen !== undefined ? externalOpen : internalOpen;
  const setOpen = (next: boolean) => {
    if (onExternalOpenChange) onExternalOpenChange(next);
    else setInternalOpen(next);
  };

  const [exchangeFilter, setExchangeFilter] = useState<Exchange>(
    preferences.preferred_market === "BSE" ? "BSE" : "NSE"
  );
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SymbolSearchItem[]>(POPULAR_PICKS);
  const [recentSymbols, setRecentSymbols] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [highlightIdx, setHighlightIdx] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const itemRefs = useRef<Array<HTMLLIElement | null>>([]);

  useEffect(() => {
    setExchangeFilter(preferences.preferred_market === "BSE" ? "BSE" : "NSE");
  }, [preferences.preferred_market]);

  useEffect(() => {
    itemRefs.current[highlightIdx]?.scrollIntoView({ block: "nearest" });
  }, [highlightIdx]);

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
    if (open) {
      const t = window.setTimeout(() => inputRef.current?.focus(), 20);
      return () => window.clearTimeout(t);
    }
  }, [open]);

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
        if (variant === "palette") {
          e.preventDefault();
          setOpen(true);
        } else if (!inInput && !document.querySelector('[aria-label="Global stock command palette"]')) {
          e.preventDefault();
          setOpen(true);
        }
      } else if (!inInput && e.key === "/" && variant === "palette") {
        e.preventDefault();
        setOpen(true);
      } else if (e.key === "Escape" && open) {
        setOpen(false);
        inputRef.current?.blur();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, variant]);

  useEffect(() => {
    if (variant !== "inline") return;
    function onDocClick(e: MouseEvent) {
      if (!containerRef.current?.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [variant]);

  useEffect(() => {
    if (!open) return;
    const trimmed = query.trim();
    if (!trimmed) {
      setResults(
        exchangeFilter === "BSE"
          ? [
              { symbol: "^BSESN", exchange: "BSE", company_name: "S&P BSE SENSEX Index", sector: "Index", index_universe: "Index" },
              ...POPULAR_PICKS.filter((p) => !p.symbol.startsWith("^")).map((p) => ({ ...p, exchange: "BSE" as Exchange })),
            ]
          : POPULAR_PICKS
      );
      setHighlightIdx(0);
      setLoading(false);
      return;
    }

    const abortController = new AbortController();
    let cancelled = false;
    setLoading(true);
    const timer = window.setTimeout(async () => {
      try {
        const items = await quantApi.searchSymbols(
          trimmed,
          exchangeFilter,
          20,
          false,
          { signal: abortController.signal }
        );
        if (!cancelled) {
          setResults(items);
          setHighlightIdx(0);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!cancelled) {
          const upper = trimmed.toUpperCase();
          setResults(
            POPULAR_PICKS.filter(
              (p) =>
                p.symbol.includes(upper) ||
                p.company_name.toUpperCase().includes(upper)
            ).map((p) => ({ ...p, exchange: exchangeFilter }))
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }, 150);

    return () => {
      cancelled = true;
      abortController.abort();
      window.clearTimeout(timer);
    };
  }, [query, open, exchangeFilter]);

  function saveRecent(sym: string) {
    const nextRecent = [sym, ...recentSymbols.filter((s) => s !== sym)].slice(0, 6);
    setRecentSymbols(nextRecent);
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(RECENT_KEY, JSON.stringify(nextRecent));
      } catch {
        /* ignore */
      }
    }
  }

  function handleSelect(
    item: SymbolSearchItem,
    destination: "chart" | "desk" | "derivatives" = "chart"
  ) {
    const sym = item.symbol.toUpperCase();
    saveRecent(sym);
    setOpen(false);
    setQuery("");
    if (onSelectSymbol) {
      onSelectSymbol(sym, item.exchange);
      return;
    }
    const base =
      destination === "derivatives"
        ? "/derivatives"
        : destination === "chart"
          ? "/chart"
          : "/desk";
    router.push(
      `${base}?symbol=${encodeURIComponent(sym)}&exchange=${encodeURIComponent(item.exchange)}`
    );
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!open) return;
    if (e.key === "ArrowDown" && results.length > 0) {
      e.preventDefault();
      setHighlightIdx((i) => Math.min(results.length - 1, i + 1));
    } else if (e.key === "ArrowUp" && results.length > 0) {
      e.preventDefault();
      setHighlightIdx((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const chosen = results[highlightIdx];
      if (chosen) {
        handleSelect(chosen, "chart");
      } else if (query.trim()) {
        handleSelect(
          {
            symbol: query.trim().toUpperCase(),
            exchange: exchangeFilter,
            company_name: query.trim().toUpperCase(),
            sector: "Equity",
          },
          "chart"
        );
      }
    }
  }

  function renderResultsBody(showDualActions: boolean) {
    return (
      <>
        {!query.trim() && recentSymbols.length > 0 && (
          <div className="border-b border-subtle px-3 py-2.5">
            <div className="mb-1.5 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              <Clock className="h-3 w-3" /> Recent Symbols
            </div>
            <div className="flex flex-wrap gap-1.5">
              {recentSymbols.map((sym) => (
                  <button
                    key={sym}
                    type="button"
                    onClick={() =>
                      handleSelect({
                        symbol: sym,
                        exchange: sym.includes("BSESN") ? "BSE" : exchangeFilter,
                        company_name: sym,
                        sector: "",
                      })
                    }
                    className="rounded border border-subtle bg-elevated px-2.5 py-1 font-mono text-[11px] font-semibold text-ink-primary hover:border-brand/50 hover:text-brand"
                  >
                    {sym}
                  </button>
              ))}
            </div>
          </div>
        )}

        <div className="p-2">
          <div className="mb-1.5 flex items-center justify-between px-2 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            <span className="flex items-center gap-1.5">
              <TrendingUp className="h-3 w-3 text-brand" />
              {query.trim()
                ? `Matches (${results.length})`
                : `Popular ${exchangeFilter} Stocks & Benchmark Indices`}
            </span>
            <div className="flex items-center gap-1.5">
              {loading && <span className="text-[10px] text-brand">Searching...</span>}
              <div className="flex rounded border border-subtle bg-elevated p-0.5 text-[9px]">
                {(["NSE", "BSE"] as Exchange[]).map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => setExchangeFilter(ex)}
                    className={cn(
                      "rounded px-1.5 py-0.5 font-semibold transition",
                      exchangeFilter === ex
                        ? "bg-brand text-slate-950"
                        : "text-ink-muted hover:text-ink-primary"
                    )}
                  >
                    {ex}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {results.length === 0 ? (
            <div className="px-3 py-5 text-center text-xs text-ink-muted">
              No catalog match for &ldquo;{query.trim()}&rdquo;. Press Enter to load{" "}
              <span className="font-mono font-bold text-ink-primary">
                {query.trim().toUpperCase()}
              </span>{" "}
              on {exchangeFilter} directly via Yahoo Finance.
            </div>
          ) : (
            <ul id={listboxId} role="listbox" className="space-y-1">
              {results.map((item, idx) => (
                <li
                  key={`${item.symbol}-${item.exchange}`}
                  id={`${listboxId}-opt-${idx}`}
                  ref={(el) => {
                    itemRefs.current[idx] = el;
                  }}
                  role="option"
                  aria-selected={idx === highlightIdx}
                  onMouseEnter={() => setHighlightIdx(idx)}
                  className={cn(
                    "flex items-center justify-between gap-3 rounded-md px-2.5 py-2 transition",
                    idx === highlightIdx
                      ? "bg-brand/15 text-ink-primary"
                      : "hover:bg-elevated/80 text-ink-secondary"
                  )}
                >
                  <button
                    type="button"
                    onClick={() => handleSelect(item, "chart")}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-ink-primary whitespace-nowrap">
                        {item.symbol}
                      </span>
                      <span className="shrink-0 rounded bg-canvas px-1.5 py-0.5 text-[9px] font-medium text-ink-muted">
                        {item.exchange}
                      </span>
                      {item.index_universe && (
                        <span className="hidden shrink-0 rounded border border-subtle px-1.5 py-0.5 text-[9px] text-sky-400 sm:inline-block">
                          {item.index_universe}
                        </span>
                      )}
                      {item.sector && (
                        <span className="hidden truncate text-[10px] text-ink-muted md:inline">
                          · {item.sector}
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-[11px] text-ink-muted">
                      {item.company_name}
                    </div>
                  </button>

                  {showDualActions && !onSelectSymbol ? (
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        onClick={() => handleSelect(item, "chart")}
                        className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2 py-1 text-[10px] font-semibold text-ink-primary hover:border-brand/50 hover:text-brand whitespace-nowrap"
                      >
                        <LineChart className="h-3 w-3 text-brand" />
                        Chart
                      </button>
                      <button
                        type="button"
                        onClick={() => handleSelect(item, "derivatives")}
                        className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-2 py-1 text-[10px] font-semibold text-amber-300 hover:bg-amber-500/20 whitespace-nowrap"
                      >
                        <Layers className="h-3 w-3" />
                        F&amp;O
                      </button>
                      {!item.symbol.startsWith("^") && (
                        <button
                          type="button"
                          onClick={() => handleSelect(item, "desk")}
                          className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-1 text-[10px] font-semibold text-emerald-400 hover:bg-emerald-500/25 whitespace-nowrap"
                        >
                          <CandlestickChart className="h-3 w-3" />
                          Trade
                        </button>
                      )}
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleSelect(item, "chart")}
                      aria-label={`Open ${item.symbol}`}
                      className="shrink-0 rounded p-1 text-brand hover:bg-brand/10"
                    >
                      <ArrowUpRight className="h-4 w-4" />
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </>
    );
  }

  // Command Palette Modal Mode (used in AppShell Header — never squishes!)
  if (variant === "palette") {
    return (
      <>
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label="Search NSE/BSE stocks or indices"
          className="hidden md:flex h-8 w-44 lg:w-64 shrink-0 items-center justify-between gap-2 rounded-md border border-subtle bg-elevated px-2.5 text-xs text-ink-muted transition hover:border-brand/50 hover:text-ink-primary"
        >
          <span className="flex min-w-0 items-center gap-2">
            <Search className="h-3.5 w-3.5 shrink-0 text-brand" />
            <span className="truncate">Search NSE / BSE...</span>
          </span>
          <kbd className="hidden shrink-0 rounded border border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[9px] text-ink-muted sm:inline-block">
            Ctrl K
          </kbd>
        </button>

        {open && (
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Global stock command palette"
            className="fixed inset-0 z-50 flex items-start justify-center bg-black/65 px-3 pt-12 sm:pt-16 backdrop-blur-sm"
            onMouseDown={(e) => {
              if (e.target === e.currentTarget) setOpen(false);
            }}
          >
            <div className="w-full max-w-xl overflow-hidden rounded-xl border border-subtle bg-surface shadow-2xl">
              <div className="flex items-center gap-2.5 border-b border-subtle px-3.5 py-2.5">
                <Search className="h-4 w-4 shrink-0 text-brand" />
                <input
                  ref={inputRef}
                  type="text"
                  role="combobox"
                  aria-expanded={open}
                  aria-controls={listboxId}
                  aria-activedescendant={
                    results[highlightIdx] ? `${listboxId}-opt-${highlightIdx}` : undefined
                  }
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Type ticker, company, sector, or NIFTY / SENSEX..."
                  className="w-full bg-transparent text-sm text-ink-primary placeholder:text-ink-muted focus:outline-none"
                />
                {query ? (
                  <button
                    type="button"
                    onClick={() => {
                      setQuery("");
                      inputRef.current?.focus();
                    }}
                    className="rounded p-1 text-ink-muted hover:text-ink-primary"
                    aria-label="Clear query"
                  >
                    <X className="h-4 w-4" />
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setOpen(false)}
                    className="rounded border border-subtle bg-elevated px-1.5 py-0.5 font-mono text-[10px] text-ink-muted hover:text-ink-primary"
                  >
                    ESC
                  </button>
                )}
              </div>

              <div className="max-h-[65vh] overflow-y-auto">
                {renderResultsBody(true)}
              </div>
            </div>
          </div>
        )}
      </>
    );
  }

  // Inline Search Mode (for /markets and /watchlist)
  return (
    <div ref={containerRef} className={cn("relative", compactMobile ? "w-full" : "w-full")}>
      <div className="relative flex items-center">
        <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-ink-muted" />
        <input
          ref={inputRef}
          type="text"
          role="combobox"
          aria-expanded={open}
          aria-controls={open ? listboxId : undefined}
          aria-activedescendant={
            open && results[highlightIdx] ? `${listboxId}-opt-${highlightIdx}` : undefined
          }
          value={query}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQuery(e.target.value);
            if (!open) setOpen(true);
          }}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          aria-label="Search NSE/BSE stocks"
          className="input-terminal h-8 w-full pl-8 pr-8 text-xs placeholder:text-ink-muted"
        />
        {query && (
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
        )}
      </div>

      {open && (
        <div className="absolute right-0 top-9 z-50 w-full min-w-[min(92vw,420px)] max-h-[380px] overflow-y-auto rounded-lg border border-subtle bg-surface shadow-2xl">
          {renderResultsBody(false)}
        </div>
      )}
    </div>
  );
}
