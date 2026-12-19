"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowUp,
  CandlestickChart,
  Check,
  Edit3,
  Plus,
  RefreshCw,
  Star,
  Trash2,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { GlobalStockSearch } from "@/components/GlobalStockSearch";
import { HelpTip } from "@/components/HelpTip";
import { TableSkeleton } from "@/components/Skeleton";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR, formatPct, toNum } from "@/lib/format";
import type { Exchange, WatchlistRecord } from "@/types/api";

export default function WatchlistPage() {
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);
  const [activeId, setActiveId] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  const [newWlName, setNewWlName] = useState("");
  const [editingName, setEditingName] = useState(false);
  const [renameText, setRenameText] = useState("");
  const [busy, setBusy] = useState(false);
  const [sortBy, setSortBy] = useState<
    "manual" | "change_desc" | "change_asc" | "price_desc" | "symbol_asc"
  >("manual");

  const loadWatchlists = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await quantApi.listWatchlists(true);
      setWatchlists(data);
      if (data.length > 0) {
        setActiveId((prev) => (data.some((w) => w.id === prev) ? prev : data[0].id));
      }
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadWatchlists();
  }, [loadWatchlists]);

  const activeWl = watchlists.find((w) => w.id === activeId) ?? watchlists[0] ?? null;

  const displayedItems = useMemo(() => {
    const items = activeWl?.items ?? [];
    if (sortBy === "manual") return items;
    return [...items].sort((a, b) => {
      if (sortBy === "symbol_asc") return a.symbol.localeCompare(b.symbol);
      if (sortBy === "change_desc") return toNum(b.change_pct) - toNum(a.change_pct);
      if (sortBy === "change_asc") return toNum(a.change_pct) - toNum(b.change_pct);
      return toNum(b.last_price) - toNum(a.last_price);
    });
  }, [activeWl?.items, sortBy]);

  async function handleCreateWatchlist(e: React.FormEvent) {
    e.preventDefault();
    if (!newWlName.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await quantApi.createWatchlist({ name: newWlName.trim() });
      setNewWlName("");
      setActiveId(created.id);
      await loadWatchlists();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleRenameSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!activeWl || !renameText.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await quantApi.renameWatchlist(activeWl.id, { name: renameText.trim() });
      setEditingName(false);
      await loadWatchlists();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleAddSymbol(symbol: string, exchange = "NSE") {
    let targetId = activeWl?.id;
    setBusy(true);
    setError(null);
    try {
      if (!targetId) {
        const created = await quantApi.createWatchlist({ name: "Positional Focus" });
        targetId = created.id;
        setActiveId(created.id);
      }
      await quantApi.addWatchlistItem(targetId, {
        symbol,
        exchange: (exchange === "BSE" ? "BSE" : "NSE") as Exchange,
      });
      await loadWatchlists();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleRemoveSymbol(symbol: string) {
    if (!activeWl) return;
    setBusy(true);
    try {
      await quantApi.removeWatchlistItem(activeWl.id, symbol);
      await loadWatchlists();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function handleMoveItem(symbol: string, dir: -1 | 1) {
    if (!activeWl) return;
    const symbols = activeWl.items.map((it) => it.symbol);
    const idx = symbols.indexOf(symbol);
    const nextIdx = idx + dir;
    if (idx === -1 || nextIdx < 0 || nextIdx >= symbols.length) return;
    const nextOrder = [...symbols];
    const [item] = nextOrder.splice(idx, 1);
    nextOrder.splice(nextIdx, 0, item);

    setBusy(true);
    try {
      await quantApi.reorderWatchlist(activeWl.id, { symbols: nextOrder });
      await loadWatchlists();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <Star className="h-4 w-4 text-warn" />
            Watchlists
          </h1>
          <p className="text-[11px] text-ink-muted">
            Organize custom lists, reorder priority candidates, track live quotes &amp; jump directly into TradingView charts
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadWatchlists()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh Quotes
        </button>
      </div>

      <ErrorBanner error={error} onRetry={loadWatchlists} />

      {/* Watchlist Tabs + Create New Watchlist */}
      <div className="panel flex flex-wrap items-center justify-between gap-3 p-3.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {watchlists.map((wl) => (
            <button
              key={wl.id}
              type="button"
              onClick={() => {
                setActiveId(wl.id);
                setEditingName(false);
              }}
              className={cn(
                "rounded-md border px-3 py-1.5 text-xs font-semibold transition",
                activeWl?.id === wl.id
                  ? "border-brand bg-brand/15 text-brand"
                  : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
              )}
            >
              {wl.name} ({wl.items.length})
            </button>
          ))}
        </div>

        <form onSubmit={handleCreateWatchlist} className="flex items-center gap-1.5">
          <input
            type="text"
            value={newWlName}
            onChange={(e) => setNewWlName(e.target.value)}
            placeholder="New list name..."
            maxLength={50}
            className="input-terminal h-8 w-44 px-2.5 text-xs"
          />
          <span className="inline-flex items-center gap-1">
            <button
              type="submit"
              disabled={busy || !newWlName.trim()}
              className="inline-flex h-8 items-center gap-1 rounded bg-brand px-3 text-xs font-semibold text-slate-950 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              Create List
            </button>
            <HelpTip topic="watchlist_create" />
          </span>
        </form>
      </div>

      {/* Add Symbol Search Bar & Active List Controls */}
      {activeWl && (
        <div className="panel flex flex-wrap items-center justify-between gap-3 p-3.5">
          <div className="flex items-center gap-2">
            {editingName ? (
              <form onSubmit={handleRenameSubmit} className="flex items-center gap-1.5">
                <input
                  type="text"
                  value={renameText}
                  onChange={(e) => setRenameText(e.target.value)}
                  className="input-terminal h-8 px-2.5 text-xs"
                  autoFocus
                />
                <button
                  type="submit"
                  className="inline-flex h-8 items-center rounded bg-emerald-500 px-2.5 text-xs font-semibold text-slate-950"
                >
                  <Check className="h-3.5 w-3.5" />
                </button>
              </form>
            ) : (
              <>
                <h2 className="text-sm font-bold text-ink-primary">{activeWl.name}</h2>
                <button
                  type="button"
                  onClick={() => {
                    setRenameText(activeWl.name);
                    setEditingName(true);
                  }}
                  title="Rename watchlist"
                  className="rounded border border-subtle bg-elevated p-1 text-ink-muted hover:text-brand"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                </button>
              </>
            )}
          </div>

          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            <div className="flex items-center gap-1">
              <select
                aria-label="Sort watchlist"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
                className="input-terminal h-8 px-2.5 text-xs"
              >
                <option value="manual">Sort: Manual order</option>
                <option value="change_desc">Sort: % change (high → low)</option>
                <option value="change_asc">Sort: % change (low → high)</option>
                <option value="price_desc">Sort: Price (high → low)</option>
                <option value="symbol_asc">Sort: Ticker (A → Z)</option>
              </select>
              <HelpTip topic="watchlist_sort" />
            </div>
            <div className="flex w-full items-center gap-1 sm:w-72">
              <div className="min-w-0 flex-1">
                <GlobalStockSearch
                  placeholder={`Add stock to "${activeWl.name}"...`}
                  onSelectSymbol={(sym, exch) => void handleAddSymbol(sym, exch)}
                />
              </div>
              <HelpTip topic="watchlist_add_symbol" />
            </div>
          </div>
        </div>
      )}

      {/* Watchlist Items Table */}
      {loading && watchlists.length === 0 ? (
        <TableSkeleton rows={6} />
      ) : !activeWl || activeWl.items.length === 0 ? (
        <div className="panel p-8 text-center text-xs text-ink-muted">
          Your watchlist is empty. Search any NSE/BSE stock above to start tracking quotes and multi-month swing setups.
        </div>
      ) : (
        <div className="panel overflow-hidden p-4">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px] text-left text-xs">
              <thead>
                <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                  <th className="py-2 pr-2">Order</th>
                  <th className="py-2 px-2">Symbol &amp; Company</th>
                  <th className="py-2 px-2">Sector</th>
                  <th className="py-2 px-2 text-right">Last Price</th>
                  <th className="py-2 px-2 text-right">Change %</th>
                  <th className="py-2 px-2 text-right">
                    <span className="inline-flex items-center gap-1">
                      Feed
                      <HelpTip topic="watchlist_feed_column" />
                    </span>
                  </th>
                  <th className="py-2 pl-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle/70">
                {displayedItems.map((item, idx) => {
                  const chg = toNum(item.change_pct);
                  return (
                    <tr key={`${item.symbol}-${idx}`} className="hover:bg-elevated/40">
                      <td className="py-2.5 pr-2">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            disabled={sortBy !== "manual" || idx === 0 || busy}
                            onClick={() => void handleMoveItem(item.symbol, -1)}
                            className="rounded border border-subtle bg-elevated p-1 text-ink-muted hover:text-ink-primary disabled:opacity-30"
                            title={
                              sortBy === "manual"
                                ? "Move up"
                                : "Switch sort to Manual order to reorder"
                            }
                          >
                            <ArrowUp className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            disabled={sortBy !== "manual" || idx === displayedItems.length - 1 || busy}
                            onClick={() => void handleMoveItem(item.symbol, 1)}
                            className="rounded border border-subtle bg-elevated p-1 text-ink-muted hover:text-ink-primary disabled:opacity-30"
                            title={
                              sortBy === "manual"
                                ? "Move down"
                                : "Switch sort to Manual order to reorder"
                            }
                          >
                            <ArrowDown className="h-3 w-3" />
                          </button>
                        </div>
                      </td>
                      <td className="py-2.5 px-2">
                        <Link
                          href={`/desk?symbol=${encodeURIComponent(item.symbol)}&exchange=${item.exchange}`}
                          className="font-mono font-bold text-brand hover:underline"
                        >
                          {item.symbol}
                        </Link>
                        <div className="text-[10px] text-ink-muted">
                          {item.company_name || item.exchange}
                        </div>
                      </td>
                      <td className="py-2.5 px-2 text-ink-secondary">
                        {item.sector || "Equity"}
                      </td>
                      <td className="py-2.5 px-2 text-right num-mono font-semibold text-ink-primary">
                        {item.last_price ? formatINR(item.last_price) : "—"}
                      </td>
                      <td
                        className={cn(
                          "py-2.5 px-2 text-right num-mono font-semibold",
                          chg >= 0 ? "text-bull" : "text-bear"
                        )}
                      >
                        {item.change_pct !== null && item.change_pct !== undefined
                          ? formatPct(item.change_pct)
                          : "—"}
                      </td>
                      <td className="py-2.5 px-2 text-right">
                        {item.freshness_tier ? (
                          <FreshnessBadge
                            tier={item.freshness_tier}
                            source={item.data_source || undefined}
                            compact
                          />
                        ) : (
                          <span className="text-[10px] text-ink-muted">—</span>
                        )}
                      </td>
                      <td className="py-2.5 pl-2 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={`/desk?symbol=${encodeURIComponent(item.symbol)}&exchange=${item.exchange}`}
                            className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-2.5 py-1 text-[10px] font-semibold text-bull hover:bg-emerald-500/25"
                          >
                            <CandlestickChart className="h-3 w-3" />
                            Trade
                          </Link>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleRemoveSymbol(item.symbol)}
                            className="rounded border border-subtle bg-elevated p-1 text-bear hover:border-rose-500/40"
                            title="Remove from watchlist"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
