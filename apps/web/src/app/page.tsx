"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { RefreshCw, Search, X } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { HelpTip } from "@/components/HelpTip";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { HelpTopicKey } from "@/lib/helpContent";
import type {
  DecimalValue,
  Exchange,
  PositionView,
  QuoteSnapshot,
} from "@/types/api";

type Universe = { symbol: string; exchange: Exchange; source: "holding" | "watchlist"; company?: string };

type Row = {
  key: string;
  symbol: string;
  exchange: Exchange;
  name: string;
  source: "holding" | "watchlist";
  quote: QuoteSnapshot | null;
  closes: number[];
  position: PositionView | null;
};

type SortKey = "chgDesc" | "chgAsc" | "priceDesc" | "symbolAsc";
type MoveFilter = "all" | "gainers" | "losers";
type SourceFilter = "all" | "holding" | "watchlist";

const MAX_STOCKS = 20;

const num = (v: DecimalValue | null | undefined): number => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

const keyOf = (symbol: string, exchange: string) => `${symbol.toUpperCase()}|${exchange}`;

const inr = (n: number, digits = 2) =>
  "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });

const signed = (n: number, digits = 2) => `${n >= 0 ? "+" : ""}${n.toLocaleString("en-IN", {
  minimumFractionDigits: digits,
  maximumFractionDigits: digits,
})}`;

const compact = (n: number) => {
  if (n >= 1e7) return (n / 1e7).toFixed(2) + " Cr";
  if (n >= 1e5) return (n / 1e5).toFixed(2) + " L";
  return n.toLocaleString("en-IN");
};

const freshnessLabel = (tier: QuoteSnapshot["freshness_tier"] | undefined) => {
  if (tier === "LIVE") return "Live";
  if (tier === "DELAYED") return "Delayed";
  if (tier === "EOD_HISTORICAL") return "Last close";
  return "";
};

const timeIst = (iso: string | undefined) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }) + " IST";
};

const toneText = (up: boolean) => (up ? "text-emerald-600 dark:text-bull" : "text-rose-600 dark:text-bear");

function Sparkline({ values, up, height = 56 }: { values: number[]; up: boolean; height?: number }) {
  if (values.length < 2) {
    return (
      <div style={{ height }} className="flex items-center justify-center text-[11px] text-ink-muted">
        No chart data
      </div>
    );
  }
  const w = 300;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const points = values
    .map((v, i) => `${(i / (values.length - 1)) * w},${height - ((v - min) / span) * (height - 6) - 3}`)
    .join(" ");
  return (
    <svg
      viewBox={`0 0 ${w} ${height}`}
      preserveAspectRatio="none"
      style={{ height }}
      className="w-full"
      role="img"
      aria-label="Price trend"
    >
      <polyline
        fill="none"
        stroke={up ? "var(--accent-bull)" : "var(--accent-bear)"}
        strokeWidth={2}
        vectorEffect="non-scaling-stroke"
        points={points}
      />
    </svg>
  );
}

function Kpi({
  label,
  value,
  sub,
  valueClass,
  helpTopic,
}: {
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  valueClass?: string;
  helpTopic?: HelpTopicKey;
}) {
  return (
    <div className="rounded-2xl border border-subtle bg-surface p-4 shadow-terminal">
      <p className="flex flex-wrap items-center gap-1 text-xs font-medium text-ink-muted">
        <span>{label}</span>
        {helpTopic && <HelpTip topic={helpTopic} />}
      </p>
      <p className={cn("mt-1 text-2xl font-bold tabular-nums tracking-tight", valueClass)}>{value}</p>
      {sub && <p className="mt-1 text-xs tabular-nums text-ink-muted">{sub}</p>}
    </div>
  );
}

export default function DashboardPage() {
  const { activePortfolioId } = useWorkspace();
  const [portfolioName, setPortfolioName] = useState<string>("");
  const [availableCash, setAvailableCash] = useState<number | null>(null);
  const [positions, setPositions] = useState<PositionView[]>([]);
  const [universe, setUniverse] = useState<Universe[]>([]);
  const [quotes, setQuotes] = useState<Record<string, QuoteSnapshot>>({});
  const [closes, setCloses] = useState<Record<string, number[]>>({});
  const [loading, setLoading] = useState(true);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [retrying, setRetrying] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortKey>("chgDesc");
  const [move, setMove] = useState<MoveFilter>("all");
  const [source, setSource] = useState<SourceFilter>("all");
  const [selectedKey, setSelectedKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);

    let pos: PositionView[] = [];
    let name = "";
    let cash: number | null = null;
    if (activePortfolioId) {
      try {
        const ws = await quantApi.getPortfolioSummary(activePortfolioId);
        name = ws.summary.name;
        cash = num(ws.summary.available_cash ?? ws.summary.cash_balance);
        pos = ws.positions;
      } catch {
        // Portfolio is optional for the dashboard; watchlist and quotes still render.
      }
    }
    setPortfolioName(name);
    setAvailableCash(cash);
    setPositions(pos);

    let watch: Universe[] = [];
    try {
      const lists = await quantApi.listWatchlists(false);
      watch = lists.flatMap((list) =>
        list.items.map((item) => ({ symbol: item.symbol, exchange: item.exchange, source: "watchlist" as const }))
      );
    } catch {
      // Watchlists are optional too.
    }

    const seen = new Set<string>();
    const list: Universe[] = [];
    for (const item of [
      ...pos.map((p) => ({ symbol: p.symbol, exchange: p.exchange, source: "holding" as const, company: p.company_name })),
      ...watch,
    ]) {
      const k = keyOf(item.symbol, item.exchange);
      if (seen.has(k)) continue;
      seen.add(k);
      list.push(item);
      if (list.length >= MAX_STOCKS) break;
    }
    setUniverse(list);

    const quoteMap: Record<string, QuoteSnapshot> = {};
    const byExchange = new Map<Exchange, string[]>();
    for (const item of list) {
      byExchange.set(item.exchange, [...(byExchange.get(item.exchange) ?? []), item.symbol]);
    }
    await Promise.all(
      Array.from(byExchange.entries()).map(async ([exchange, symbols]) => {
        try {
          const rows = await quantApi.getQuotesBatch(symbols, exchange);
          for (const q of rows) quoteMap[keyOf(q.symbol, q.exchange)] = q;
        } catch {
          // Each card shows its own unavailable state; nothing global to report.
        }
      })
    );
    setQuotes(quoteMap);
    setUpdatedAt(new Date());
    setLoading(false);

    const closeMap: Record<string, number[]> = {};
    await Promise.all(
      list.map(async (item) => {
        try {
          const candles = await quantApi.getCandles(item.symbol, "1d", 30, item.exchange);
          closeMap[keyOf(item.symbol, item.exchange)] = candles.bars.map((b) => num(b.close));
        } catch {
          // Sparkline is optional.
        }
      })
    );
    setCloses(closeMap);
  }, [activePortfolioId]);

  useEffect(() => {
    void load();
  }, [load]);

  const rows: Row[] = useMemo(() => {
    const posMap = new Map(positions.map((p) => [keyOf(p.symbol, p.exchange), p]));
    return universe.map((u) => {
      const k = keyOf(u.symbol, u.exchange);
      return {
        key: k,
        symbol: u.symbol,
        exchange: u.exchange,
        name: quotes[k]?.company_name || u.company || u.symbol,
        source: u.source,
        quote: quotes[k] ?? null,
        closes: closes[k] ?? [],
        position: posMap.get(k) ?? null,
      };
    });
  }, [universe, quotes, closes, positions]);

  const kpis = useMemo(() => {
    let value = 0;
    let cost = 0;
    let pnl = 0;
    for (const p of positions) {
      const qty = num(p.quantity);
      value += num(p.market_value);
      cost += qty * num(p.avg_entry_price);
      pnl += num(p.unrealized_pnl);
    }
    const withQuote = rows.filter((r) => r.quote);
    const gainers = withQuote.filter((r) => num(r.quote?.change_pct) > 0).length;
    const losers = withQuote.filter((r) => num(r.quote?.change_pct) < 0).length;
    const dayPnl = positions.reduce((acc, p) => {
      const q = rows.find((r) => r.key === keyOf(p.symbol, p.exchange))?.quote;
      return acc + (q ? num(q.change) * num(p.quantity) : 0);
    }, 0);
    return { value, cost, pnl, pnlPct: cost > 0 ? (pnl / cost) * 100 : 0, gainers, losers, dayPnl };
  }, [positions, rows]);

  const movers = useMemo(() => {
    const withQuote = rows.filter((r) => r.quote).sort((a, b) => num(b.quote?.change_pct) - num(a.quote?.change_pct));
    return {
      up: withQuote.filter((r) => num(r.quote?.change_pct) > 0).slice(0, 3),
      down: withQuote.filter((r) => num(r.quote?.change_pct) < 0).slice(-3).reverse(),
    };
  }, [rows]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rows
      .filter((r) => {
        if (source !== "all" && r.source !== source) return false;
        const chg = num(r.quote?.change_pct);
        if (move === "gainers" && chg <= 0) return false;
        if (move === "losers" && chg >= 0) return false;
        if (q && !`${r.symbol} ${r.name}`.toLowerCase().includes(q)) return false;
        return true;
      })
      .sort((a, b) => {
        const ca = num(a.quote?.change_pct);
        const cb = num(b.quote?.change_pct);
        if (sort === "chgDesc") return cb - ca;
        if (sort === "chgAsc") return ca - cb;
        if (sort === "priceDesc") return num(b.quote?.last_price) - num(a.quote?.last_price);
        return a.symbol.localeCompare(b.symbol);
      });
  }, [rows, search, source, move, sort]);

  const retryQuote = async (row: Row) => {
    setRetrying(row.key);
    try {
      const q = await quantApi.getQuote(row.symbol, row.exchange);
      setQuotes((prev) => ({ ...prev, [row.key]: q }));
    } catch {
      // Stays in the unavailable state; the user can retry again.
    } finally {
      setRetrying(null);
    }
  };

  const selected = selectedKey ? rows.find((r) => r.key === selectedKey) ?? null : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedKey(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const chipClass = (active: boolean) =>
    cn(
      "rounded-full border px-3 py-1 text-xs font-medium transition",
      active
        ? "border-slate-900 bg-slate-900 text-white dark:border-brand dark:bg-brand"
        : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
    );

  return (
    <div className="mx-auto max-w-7xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-lg font-bold tracking-tight">{portfolioName || "Dashboard"}</h1>
          <p className="flex flex-wrap items-center gap-1 text-xs text-ink-muted">
            <span>
              {updatedAt ? `Updated ${updatedAt.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}` : "Loading prices…"}
              {" · "}Holdings and watchlist
            </span>
            <HelpTip topic="dash_card_legend" />
          </p>
        </div>
        <button
          type="button"
          onClick={load}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-subtle bg-surface px-3 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink-primary disabled:opacity-60"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Kpi
          label="Portfolio Value"
          helpTopic="dash_portfolio_value"
          value={positions.length ? inr(kpis.value, 0) : "—"}
          sub={positions.length ? `Cost ${inr(kpis.cost, 0)} · ${positions.length} holdings` : "No holdings yet"}
        />
        <Kpi
          label="Unrealized P&L"
          helpTopic="dash_unrealized_pnl"
          value={positions.length ? `${signed(kpis.pnl, 0)}` : "—"}
          valueClass={cn(kpis.pnl >= 0 ? "text-emerald-600 dark:text-bull" : "text-rose-600 dark:text-bear")}
          sub={positions.length ? `${signed(kpis.pnlPct, 1)}% vs average buy` : undefined}
        />
        <Kpi
          label="Today's Breadth"
          helpTopic="dash_breadth"
          value={
            <span className="inline-flex items-baseline gap-2">
              <span className="text-emerald-600 dark:text-bull">{kpis.gainers}</span>
              <span className="text-xs font-normal text-ink-muted">up</span>
              <span className="text-rose-600 dark:text-bear">{kpis.losers}</span>
              <span className="text-xs font-normal text-ink-muted">down</span>
            </span>
          }
          sub={positions.length ? `Holdings today ${signed(kpis.dayPnl, 0)}` : undefined}
        />
        <Kpi
          label="Available Cash"
          helpTopic="dash_available_cash"
          value={availableCash !== null ? inr(availableCash, 0) : "—"}
          sub="Virtual funds"
        />
      </section>

      <section className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="rounded-2xl border border-subtle bg-surface p-5 shadow-terminal lg:col-span-3">
          <div className="mb-4 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">Biggest Movers Today</h2>
            <span className="text-xs text-ink-muted">Click any stock for details</span>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <MoverColumn title="Top Gainers" tone="up" items={movers.up} onOpen={setSelectedKey} />
            <MoverColumn title="Top Decliners" tone="down" items={movers.down} onOpen={setSelectedKey} />
          </div>
        </div>
      </section>

      <section className="space-y-3 rounded-2xl border border-subtle bg-surface p-4 shadow-terminal">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <label className="relative max-w-md flex-1">
            <span className="sr-only">Search stocks</span>
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ticker or company"
              className="w-full rounded-xl border border-subtle bg-elevated py-2 pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-brand/40"
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-ink-muted">
            Sort
            <select
              value={sort}
              onChange={(e) => setSort(e.target.value as SortKey)}
              className="rounded-xl border border-subtle bg-elevated px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-brand/40"
            >
              <option value="chgDesc">% change (high → low)</option>
              <option value="chgAsc">% change (low → high)</option>
              <option value="priceDesc">Price (high → low)</option>
              <option value="symbolAsc">Ticker (A → Z)</option>
            </select>
          </label>
        </div>
        <div className="flex flex-wrap items-center gap-2 border-t border-subtle pt-3">
          {(["all", "holding", "watchlist"] as SourceFilter[]).map((s) => (
            <button key={s} type="button" onClick={() => setSource(s)} className={chipClass(source === s)}>
              {s === "all" ? "All" : s === "holding" ? "Holdings" : "Watchlist"}
            </button>
          ))}
          <span className="mx-1 h-4 w-px bg-subtle" />
          {(["all", "gainers", "losers"] as MoveFilter[]).map((m) => (
            <button key={m} type="button" onClick={() => setMove(m)} className={chipClass(move === m)}>
              {m === "all" ? "Any move" : m === "gainers" ? "Gainers" : "Losers"}
            </button>
          ))}
          <span className="mx-1 h-4 w-px bg-subtle" />
          <span className="inline-flex items-center gap-1 text-[11px] text-ink-muted">
            Filters
            <HelpTip topic="dash_filters" />
          </span>
        </div>
      </section>

      <div className="flex items-center justify-between px-1 text-xs text-ink-muted">
        <p className="flex items-center gap-1">
          Showing {visible.length} of {rows.length} stocks
          <HelpTip topic="dash_universe_cap" />
        </p>
        <Link href="/chart" className="hover:text-ink-primary">Open chart →</Link>
      </div>

      {loading && rows.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-subtle p-10 text-center text-sm text-ink-muted">
          Loading your stocks…
        </div>
      ) : rows.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-subtle p-10 text-center">
          <p className="text-sm font-medium">No stocks yet</p>
          <p className="mt-1 text-xs text-ink-muted">Add a stock to a watchlist or buy one on the Trade desk.</p>
          <div className="mt-4 flex justify-center gap-2">
            <Link href="/watchlist" className="rounded-lg bg-brand px-4 py-1.5 text-xs font-medium text-white">Open watchlist</Link>
            <Link href="/desk" className="rounded-lg border border-subtle px-4 py-1.5 text-xs font-medium">Trade desk</Link>
          </div>
        </div>
      ) : visible.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-subtle p-10 text-center">
          <p className="text-sm font-medium">No stocks match your filters.</p>
          <button
            type="button"
            onClick={() => { setSearch(""); setSource("all"); setMove("all"); }}
            className="mt-3 rounded-lg bg-brand px-4 py-1.5 text-xs font-medium text-white"
          >
            Reset filters
          </button>
        </div>
      ) : (
        <section className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visible.map((row) => (
            <StockCard
              key={row.key}
              row={row}
              retrying={retrying === row.key}
              onOpen={() => setSelectedKey(row.key)}
              onRetry={() => retryQuote(row)}
            />
          ))}
        </section>
      )}

      {selected && <DetailModal row={selected} onClose={() => setSelectedKey(null)} />}
    </div>
  );
}

function MoverColumn({
  title,
  tone,
  items,
  onOpen,
}: {
  title: string;
  tone: "up" | "down";
  items: Row[];
  onOpen: (key: string) => void;
}) {
  return (
    <div>
      <p className={cn("mb-2 text-xs font-semibold uppercase tracking-wide", tone === "up" ? "text-emerald-600 dark:text-bull" : "text-rose-600 dark:text-bear")}>
        {title}
      </p>
      <div className="space-y-2">
        {items.length === 0 && <p className="text-xs text-ink-muted">Nothing here today.</p>}
        {items.map((r) => {
          const chg = num(r.quote?.change_pct);
          return (
            <button
              key={r.key}
              type="button"
              onClick={() => onOpen(r.key)}
              className="flex w-full items-center justify-between gap-2 rounded-xl border border-subtle px-3 py-2 text-left transition hover:bg-elevated"
            >
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{r.symbol}</p>
                <p className="truncate text-[11px] text-ink-muted">{r.name}</p>
              </div>
              <div className="shrink-0 text-right">
                <p className="text-sm font-semibold tabular-nums">{inr(num(r.quote?.last_price))}</p>
                <p className={cn("text-xs font-semibold tabular-nums", toneText(chg >= 0))}>
                  {signed(chg)}%
                </p>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function StockCard({
  row,
  retrying,
  onOpen,
  onRetry,
}: {
  row: Row;
  retrying: boolean;
  onOpen: () => void;
  onRetry: () => void;
}) {
  const q = row.quote;
  if (!q) {
    return (
      <article className="flex flex-col gap-3 rounded-2xl border border-dashed border-subtle bg-surface p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <p className="text-base font-bold tracking-tight">{row.symbol}</p>
            <p className="truncate text-xs text-ink-muted">{row.name}</p>
          </div>
          <span className="rounded-full border border-subtle px-2 py-0.5 text-[10px] text-ink-muted">
            {row.exchange}
          </span>
        </div>
        <p className="text-xs text-ink-muted">Price is temporarily unavailable.</p>
        <button
          type="button"
          onClick={onRetry}
          disabled={retrying}
          className="self-start rounded-lg border border-subtle px-3 py-1 text-xs font-medium text-ink-secondary hover:text-ink-primary disabled:opacity-60"
        >
          {retrying ? "Retrying…" : "Retry"}
        </button>
      </article>
    );
  }

  const up = num(q.change) >= 0;
  const last = num(q.last_price);
  const low52 = num(q.week52_low);
  const high52 = num(q.week52_high);
  const span = Math.max(high52 - low52, 0.01);
  const pct52 = high52 > low52 ? Math.min(100, Math.max(0, ((last - low52) / span) * 100)) : 0;

  return (
    <article className="card-hover flex flex-col gap-3 rounded-2xl border border-subtle bg-surface p-4 shadow-terminal">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onOpen}
              className="text-base font-bold tracking-tight transition hover:text-brand"
            >
              {row.symbol}
            </button>
            <span className="rounded-full border border-subtle px-2 py-0.5 text-[10px] font-medium text-ink-muted">
              {row.source === "holding" ? "Holding" : "Watchlist"}
            </span>
          </div>
          <p className="mt-0.5 truncate text-xs text-ink-muted">{row.name}</p>
        </div>
        <div className="shrink-0 text-right">
          <p className="text-base font-bold tabular-nums">{inr(last)}</p>
          <p className={cn("text-xs font-semibold tabular-nums", toneText(up))}>
            {signed(num(q.change))} ({signed(num(q.change_pct))}%)
          </p>
        </div>
      </div>

      <Sparkline values={row.closes} up={up} height={56} />

      <div className="space-y-1">
        <div className="flex justify-between text-[11px] tabular-nums text-ink-muted">
          <span>52W L {inr(low52, 0)}</span>
          <span>52W H {inr(high52, 0)}</span>
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
          <div className={cn("h-full rounded-full", up ? "bg-emerald-500" : "bg-rose-500")} style={{ width: `${pct52.toFixed(1)}%` }} />
        </div>
      </div>

      <div className="flex items-center justify-between gap-2 border-t border-subtle pt-2 text-[11px] text-ink-muted">
        <span className="truncate">
          {freshnessLabel(q.freshness_tier)} · {timeIst(q.quote_ts)}
        </span>
        <button type="button" onClick={onOpen} className="shrink-0 font-medium text-brand hover:underline">
          Details →
        </button>
      </div>
    </article>
  );
}

function DetailModal({ row, onClose }: { row: Row; onClose: () => void }) {
  const q = row.quote;
  const p = row.position;
  if (!q) return null;
  const up = num(q.change) >= 0;
  const last = num(q.last_price);

  const metrics: Array<{ label: string; value: string; helpTopic?: HelpTopicKey }> = [
    { label: "Open", value: inr(num(q.day_open)) },
    { label: "Prev close", value: inr(num(q.prev_close)) },
    { label: "Day range", value: `${inr(num(q.day_low))} – ${inr(num(q.day_high))}` },
    { label: "52W range", value: `${inr(num(q.week52_low), 0)} – ${inr(num(q.week52_high), 0)}` },
    { label: "Volume", value: compact(q.volume), helpTopic: "dash_volume_units" },
    { label: "Source", value: `${q.source} · ${freshnessLabel(q.freshness_tier)}` },
  ];

  const qty = p ? num(p.quantity) : 0;
  const avg = p ? num(p.avg_entry_price) : 0;
  const liveValue = last * qty;
  const costValue = avg * qty;
  const pnl = liveValue - costValue;
  const pnlPct = costValue > 0 ? (pnl / costValue) * 100 : 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--modal-backdrop)] p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="detail-title"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-subtle bg-surface shadow-2xl">
        <div className="sticky top-0 flex items-start justify-between gap-4 border-b border-subtle bg-surface/95 px-5 py-4 backdrop-blur">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 id="detail-title" className="text-lg font-bold tracking-tight">{row.symbol}</h3>
              <span className="rounded bg-elevated px-2 py-0.5 text-[11px] font-medium text-ink-secondary">{row.exchange}</span>
              <span className="rounded-full border border-subtle px-2 py-0.5 text-[11px] text-ink-muted">
                {row.source === "holding" ? "Holding" : "Watchlist"}
              </span>
            </div>
            <p className="mt-0.5 truncate text-xs text-ink-muted">{row.name}</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-ink-muted hover:bg-elevated">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-5 p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <div>
              <span className="text-3xl font-bold tabular-nums tracking-tight">{inr(last)}</span>
              <span className={cn("ml-2 text-sm font-semibold tabular-nums", toneText(up))}>
                {signed(num(q.change))} ({signed(num(q.change_pct))}%)
              </span>
            </div>
            <span className="text-xs text-ink-muted">{freshnessLabel(q.freshness_tier)} · {timeIst(q.quote_ts)}</span>
          </div>

          <div className="rounded-xl border border-subtle bg-elevated/50 p-3">
            <p className="mb-2 text-[11px] font-medium text-ink-muted">Last 30 sessions</p>
            <Sparkline values={row.closes} up={up} height={180} />
          </div>

          {p && (
            <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/50 p-4 dark:border-emerald-800/60 dark:bg-emerald-950/30">
              <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-emerald-700 dark:text-bull">
                Your holding
                <HelpTip topic="dash_holding_breakdown" />
              </h4>
              <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                <div><p className="text-ink-muted">Qty</p><p className="mt-0.5 font-semibold tabular-nums">{qty}</p></div>
                <div><p className="text-ink-muted">Avg buy</p><p className="mt-0.5 font-semibold tabular-nums">{inr(avg)}</p></div>
                <div><p className="text-ink-muted">Value</p><p className="mt-0.5 font-semibold tabular-nums">{inr(liveValue, 0)}</p></div>
                <div>
                  <p className="text-ink-muted">Unrealized P&amp;L</p>
                  <p className={cn("mt-0.5 font-semibold tabular-nums", toneText(pnl >= 0))}>
                    {signed(pnl, 0)} ({signed(pnlPct, 1)}%)
                  </p>
                </div>
              </div>
            </div>
          )}

          <div>
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-ink-muted">Key metrics</h4>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {metrics.map((m) => (
                <div key={m.label} className="rounded-xl border border-subtle bg-elevated/60 p-2.5">
                  <p className="flex items-center gap-1 text-[11px] text-ink-muted">
                    {m.label}
                    {m.helpTopic && <HelpTip topic={m.helpTopic} />}
                  </p>
                  <p className="mt-0.5 text-xs font-semibold tabular-nums">{m.value}</p>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end gap-2">
            <Link
              href={`/chart?symbol=${encodeURIComponent(row.symbol)}&exchange=${row.exchange}`}
              className="rounded-lg border border-subtle px-4 py-2 text-xs font-medium hover:bg-elevated"
            >
              Open chart
            </Link>
            <Link
              href={`/desk?symbol=${encodeURIComponent(row.symbol)}&exchange=${row.exchange}&side=BUY`}
              className="rounded-lg bg-brand px-4 py-2 text-xs font-medium text-white hover:opacity-90"
            >
              Trade
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
