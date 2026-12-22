"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowUpRight,
  CandlestickChart,
  Clock,
  LineChart,
  Loader2,
  Search,
  TrendingUp,
  X,
} from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { Exchange, SymbolSearchItem } from "@/types/api";

const RECENT_KEY = "vtl_recent_searched_symbols_v1";

type RecentEntry = {
  symbol: string;
  exchange: Exchange;
  company_name?: string;
};

function oppositeExchange(value: unknown, symbol: string): Exchange {
  if (value === "BSE" || value === "NSE") return value;
  return symbol.toUpperCase().includes("BSESN") ? "BSE" : "NSE";
}

function escapeRegex(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function HighlightMatch({ text, query }: { text: string; query: string }) {
  const trimmed = query.trim();
  if (!trimmed) return <>{text}</>;
  const terms = Array.from(
    new Set(
      trimmed
        .split(/\s+/)
        .filter(Boolean)
        .map(escapeRegex)
    )
  ).sort((a, b) => b.length - a.length);
  if (terms.length === 0) return <>{text}</>;
  const regex = new RegExp(`(${terms.join("|")})`, "ig");
  const parts = text.split(regex);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <mark
            key={index}
            className="rounded bg-brand/20 px-0.5 font-semibold text-brand"
          >
            {part}
          </mark>
        ) : (
          <React.Fragment key={index}>{part}</React.Fragment>
        )
      )}
    </>
  );
}

const POPULAR_PICKS: SymbolSearchItem[] = [
  { symbol: "^NSEI", exchange: "NSE", company_name: "NIFTY 50 Index", sector: "Index", index_universe: "Index" },
  { symbol: "^NSEBANK", exchange: "NSE", company_name: "NIFTY Bank Index", sector: "Index", index_universe: "Index" },
  { symbol: "RELIANCE", exchange: "NSE", company_name: "Reliance Industries Ltd.", sector: "Energy", index_universe: "NIFTY 50" },
  { symbol: "TCS", exchange: "NSE", company_name: "Tata Consultancy Services Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "HDFCBANK", exchange: "NSE", company_name: "HDFC Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "INFY", exchange: "NSE", company_name: "Infosys Ltd.", sector: "IT", index_universe: "NIFTY 50" },
  { symbol: "ICICIBANK", exchange: "NSE", company_name: "ICICI Bank Ltd.", sector: "Banking", index_universe: "NIFTY 50" },
  { symbol: "SBIN", exchange: "NSE", company_name: "State Bank of India", sector: "Banking", index_universe: "NIFTY 50" },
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
  const [recentSymbols, setRecentSymbols] = useState<RecentEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [highlightIdx, setHighlightIdx] = useState(0);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const itemRefs = useRef<Array<HTMLLIElement | null>>([]);
  const searchCacheRef = useRef<Map<string, SymbolSearchItem[]>>(new Map());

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
        const parsed: unknown = JSON.parse(saved);
        if (Array.isArray(parsed)) {
          const entries: RecentEntry[] = [];
          for (const raw of parsed.slice(0, 8)) {
            if (typeof raw === "string" && raw.trim()) {
              entries.push({
                symbol: raw.trim().toUpperCase(),
                exchange: oppositeExchange(undefined, raw),
              });
            } else if (raw && typeof raw === "object") {
              const record = raw as Record<string, unknown>;
              if (typeof record.symbol === "string" && record.symbol.trim()) {
                const sym = record.symbol.trim().toUpperCase();
                entries.push({
                  symbol: sym,
                  exchange: oppositeExchange(record.exchange, sym),
                  company_name:
                    typeof record.company_name === "string"
                      ? record.company_name
                      : undefined,
                });
              }
            }
          }
          setRecentSymbols(entries.slice(0, 8));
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

    const cacheKey = `${exchangeFilter}|${trimmed.toLowerCase()}`;
    const cached = searchCacheRef.current.get(cacheKey);
    if (cached) {
      setResults(cached);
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
          const cache = searchCacheRef.current;
          if (cache.size >= 100) cache.clear();
          cache.set(cacheKey, items);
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
    }, 120);

    return () => {
      cancelled = true;
      abortController.abort();
      window.clearTimeout(timer);
    };
  }, [query, open, exchangeFilter]);

  function saveRecent(item: SymbolSearchItem) {
    const sym = item.symbol.toUpperCase();
    const entry: RecentEntry = {
      symbol: sym,
      exchange: item.exchange,
      company_name: item.company_name || undefined,
    };
    const nextRecent = [
      entry,
      ...recentSymbols.filter((s) => s.symbol !== sym),
    ].slice(0, 8);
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
    destination: "chart" | "desk" = "chart"
  ) {
    const sym = item.symbol.toUpperCase();
    saveRecent(item);
    setOpen(false);
    setQuery("");
    if (onSelectSymbol) {
      onSelectSymbol(sym, item.exchange);
      return;
    }
    const base = destination === "chart" ? "/chart" : "/desk";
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
              {recentSymbols.map((entry) => (
                <button
                  key={`${entry.symbol}-${entry.exchange}`}
                  type="button"
                  onClick={() =>
                    handleSelect({
                      symbol: entry.symbol,
                      exchange: entry.exchange,
                      company_name: entry.company_name ?? entry.symbol,
                      sector: "",
                    })
                  }
                  title={entry.company_name ?? entry.symbol}
                  className="rounded border border-subtle bg-elevated px-2.5 py-1 font-mono text-[11px] font-semibold text-ink-primary hover:border-brand/50 hover:text-brand"
                >
                  {entry.symbol}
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
              {loading && (
                <Loader2 className="h-3 w-3 animate-spin text-brand" aria-label="Searching" />
              )}
              <div className="flex rounded border border-subtle bg-elevated p-0.5 text-[9px]">
                {(["NSE", "BSE"] as Exchange[]).map((ex) => (
                  <button
                    key={ex}
                    type="button"
                    onClick={() => setExchangeFilter(ex)}
                    className={cn(
                      "rounded px-1.5 py-0.5 font-semibold transition",
                      exchangeFilter === ex
                        ? "bg-brand text-white"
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
              {loading ? (
                "Searching stocks and indices..."
              ) : (
                <>
                  No match for &ldquo;{query.trim()}&rdquo;. Press Enter to load{" "}
                  <span className="font-mono font-bold text-ink-primary">
                    {query.trim().toUpperCase()}
                  </span>{" "}
                  on {exchangeFilter} directly.
                </>
              )}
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
                    "flex items-center justify-between gap-3 rounded-md border-l-2 px-2.5 py-2 transition",
                    idx === highlightIdx
                      ? "border-brand bg-brand/15 text-ink-primary"
                      : "border-transparent hover:bg-elevated/80 text-ink-secondary"
                  )}
                >
                  <button
                    type="button"
                    onClick={() => handleSelect(item, "chart")}
                    className="min-w-0 flex-1 cursor-pointer text-left"
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-ink-primary whitespace-nowrap">
                        <HighlightMatch text={item.symbol} query={query} />
                      </span>
                      <span className="shrink-0 rounded bg-canvas px-1.5 py-0.5 text-[9px] font-medium text-ink-muted">
                        {item.exchange}
                      </span>
                      {item.index_universe && (
                        <span className="hidden shrink-0 rounded border border-subtle px-1.5 py-0.5 text-[9px] text-sky-700 dark:text-sky-400 sm:inline-block">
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
                      <HighlightMatch text={item.company_name} query={query} />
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
                      {!item.symbol.startsWith("^") && (
                        <button
                          type="button"
                          onClick={() => handleSelect(item, "desk")}
                          className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2 py-1 text-[10px] font-semibold text-bull hover:bg-emerald-500/25 whitespace-nowrap"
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
          className="flex h-9 w-[min(42vw,15rem)] shrink-0 items-center justify-between gap-2 rounded-lg border border-white/15 bg-white/10 px-2.5 text-xs text-[#D5E1F5] transition hover:border-white/30 hover:bg-white/15 hover:text-white sm:w-52 lg:w-60"
        >
          <span className="flex min-w-0 items-center gap-2">
            <Search className="h-3.5 w-3.5 shrink-0 text-gold" />
            <span className="truncate">Search NSE / BSE...</span>
          </span>
          <kbd className="hidden shrink-0 rounded border border-white/20 bg-white/10 px-1.5 py-0.5 font-mono text-[9px] text-[#D5E1F5] sm:inline-block">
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
            <div className="w-full max-w-2xl overflow-hidden rounded-xl border border-subtle bg-surface shadow-2xl">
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
                  placeholder="Search stocks or indices — e.g. RELIANCE, HDFC Bank, NIFTY, typos ok..."
                  autoComplete="off"
                  autoCorrect="off"
                  spellCheck={false}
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

              <div className="max-h-[62vh] overflow-y-auto">
                {renderResultsBody(true)}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-subtle bg-elevated/40 px-3.5 py-2 text-[10px] text-ink-muted">
                <div className="flex items-center gap-3">
                  <span className="inline-flex items-center gap-1">
                    <kbd className="rounded border border-subtle bg-canvas px-1 py-0.5 font-mono text-[9px]">↑</kbd>
                    <kbd className="rounded border border-subtle bg-canvas px-1 py-0.5 font-mono text-[9px]">↓</kbd>
                    Navigate
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <kbd className="rounded border border-subtle bg-canvas px-1 py-0.5 font-mono text-[9px]">Enter</kbd>
                    Open chart
                  </span>
                  <span className="hidden items-center gap-1 sm:inline-flex">
                    <kbd className="rounded border border-subtle bg-canvas px-1 py-0.5 font-mono text-[9px]">Esc</kbd>
                    Close
                  </span>
                </div>
                <span>Chart · Trade from result</span>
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
