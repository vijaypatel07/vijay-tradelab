"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Bell, Bookmark, Plus, Radar, RefreshCw, Trash2 } from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { HelpTip } from "@/components/HelpTip";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTimeIST, formatINR, formatPct, toNum } from "@/lib/format";
import type {
  AlertCondition,
  AlertRecord,
  Exchange,
  ScannerHit,
  WatchlistRecord,
} from "@/types/api";

const DEFAULT_SCAN_SYMBOLS =
  "RELIANCE, TCS, INFY, HDFCBANK, ICICIBANK, SBIN, TATAMOTORS, ITC, BHARTIARTL, LT, WIPRO, AXISBANK";

export default function ScannerAlertsPage() {
  const [symbolsInput, setSymbolsInput] = useState(DEFAULT_SCAN_SYMBOLS);
  const [timeframe, setTimeframe] = useState("1d");
  const [rsiBelow, setRsiBelow] = useState("");
  const [rsiAbove, setRsiAbove] = useState("");
  const [aboveEma20, setAboveEma20] = useState<"ANY" | "TRUE" | "FALSE">("ANY");
  const [minRelVol, setMinRelVol] = useState("");
  const [macdBullishOnly, setMacdBullishOnly] = useState(false);

  const [hits, setHits] = useState<ScannerHit[]>([]);
  const [scanning, setScanning] = useState(false);
  const [scanError, setScanError] = useState<unknown>(null);

  // Watchlists & Alerts
  const [watchlists, setWatchlists] = useState<WatchlistRecord[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [newWatchlistName, setNewWatchlistName] = useState("");
  const [selectedWlId, setSelectedWlId] = useState("");
  const [addWlSymbol, setAddWlSymbol] = useState("");
  const [addWlNotes, setAddWlNotes] = useState("");

  const [alertSymbol, setAlertSymbol] = useState("RELIANCE");
  const [alertExchange, setAlertExchange] = useState<Exchange>("NSE");
  const [alertCondition, setAlertCondition] = useState<AlertCondition>("ABOVE");
  const [alertThreshold, setAlertThreshold] = useState("3000");
  const [savingMeta, setSavingMeta] = useState(false);
  const [metaError, setMetaError] = useState<unknown>(null);

  const runScan = useCallback(async () => {
    setScanning(true);
    setScanError(null);
    const symbols = symbolsInput
      .split(/[\s,]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    try {
      const res = await quantApi.runScanner({
        symbols,
        timeframe,
        rsi_below: rsiBelow ? Number(rsiBelow) : null,
        rsi_above: rsiAbove ? Number(rsiAbove) : null,
        above_ema20:
          aboveEma20 === "ANY" ? null : aboveEma20 === "TRUE" ? true : false,
        min_rel_volume: minRelVol ? Number(minRelVol) : null,
        macd_bullish_only: macdBullishOnly,
      });
      setHits(res);
    } catch (err) {
      setScanError(err);
    } finally {
      setScanning(false);
    }
  }, [
    symbolsInput,
    timeframe,
    rsiBelow,
    rsiAbove,
    aboveEma20,
    minRelVol,
    macdBullishOnly,
  ]);

  const loadWatchlistsAndAlerts = useCallback(async () => {
    try {
      const [wls, alts] = await Promise.all([
        quantApi.listWatchlists(),
        quantApi.listAlerts(),
      ]);
      setWatchlists(wls);
      setAlerts(alts);
      setSelectedWlId((prev) => prev || wls[0]?.id || "");
    } catch {
      /* handled softly */
    }
  }, []);

  useEffect(() => {
    void loadWatchlistsAndAlerts();
    void runScan();
  }, [loadWatchlistsAndAlerts, runScan]);

  function applyPreset(preset: "OVERSOLD" | "MOMENTUM" | "MACD" | "CLEAR") {
    if (preset === "OVERSOLD") {
      setRsiBelow("35");
      setRsiAbove("");
      setAboveEma20("ANY");
      setMinRelVol("");
      setMacdBullishOnly(false);
    } else if (preset === "MOMENTUM") {
      setRsiBelow("");
      setRsiAbove("50");
      setAboveEma20("TRUE");
      setMinRelVol("1.2");
      setMacdBullishOnly(false);
    } else if (preset === "MACD") {
      setRsiBelow("");
      setRsiAbove("");
      setAboveEma20("TRUE");
      setMinRelVol("");
      setMacdBullishOnly(true);
    } else {
      setRsiBelow("");
      setRsiAbove("");
      setAboveEma20("ANY");
      setMinRelVol("");
      setMacdBullishOnly(false);
    }
  }

  async function handleCreateWatchlist(e: React.FormEvent) {
    e.preventDefault();
    if (!newWatchlistName.trim()) return;
    setSavingMeta(true);
    setMetaError(null);
    try {
      const created = await quantApi.createWatchlist({
        name: newWatchlistName.trim(),
      });
      setNewWatchlistName("");
      await loadWatchlistsAndAlerts();
      if (created?.id) setSelectedWlId(created.id);
    } catch (err) {
      setMetaError(err);
    } finally {
      setSavingMeta(false);
    }
  }

  async function handleAddWatchlistItem(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedWlId || !addWlSymbol.trim()) return;
    setSavingMeta(true);
    setMetaError(null);
    try {
      await quantApi.addWatchlistItem(selectedWlId, {
        symbol: addWlSymbol.trim().toUpperCase(),
        exchange: "NSE",
        notes: addWlNotes.trim(),
      });
      setAddWlSymbol("");
      setAddWlNotes("");
      await loadWatchlistsAndAlerts();
    } catch (err) {
      setMetaError(err);
    } finally {
      setSavingMeta(false);
    }
  }

  async function handleRemoveWatchlistItem(wlId: string, symbol: string) {
    try {
      await quantApi.removeWatchlistItem(wlId, symbol);
      await loadWatchlistsAndAlerts();
    } catch (err) {
      setMetaError(err);
    }
  }

  async function handleCreateAlert(e: React.FormEvent) {
    e.preventDefault();
    if (!alertSymbol.trim() || !alertThreshold) return;
    setSavingMeta(true);
    setMetaError(null);
    try {
      await quantApi.createAlert({
        symbol: alertSymbol.trim().toUpperCase(),
        exchange: alertExchange,
        condition: alertCondition,
        threshold: Number(alertThreshold),
      });
      await loadWatchlistsAndAlerts();
    } catch (err) {
      setMetaError(err);
    } finally {
      setSavingMeta(false);
    }
  }

  async function handleDeleteAlert(id: string) {
    try {
      await quantApi.deleteAlert(id);
      setAlerts((prev) => prev.filter((a) => a.id !== id));
    } catch (err) {
      setMetaError(err);
    }
  }

  async function handleEvaluateAlerts() {
    setSavingMeta(true);
    setMetaError(null);
    try {
      await quantApi.evaluateAlerts();
      await loadWatchlistsAndAlerts();
    } catch (err) {
      setMetaError(err);
    } finally {
      setSavingMeta(false);
    }
  }

  const activeWatchlist =
    watchlists.find((w) => w.id === selectedWlId) ?? watchlists[0] ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <Radar className="h-4 w-4 text-brand" />
            NSE Technical Scanner, Watchlists & Alerts
          </h1>
          <p className="text-[11px] text-ink-muted">
            Screen NSE equities across RSI(14), EMA20/50 trend, Relative Volume & MACD
            crosses
          </p>
        </div>
      </div>

      <ErrorBanner error={scanError} onRetry={runScan} />
      <ErrorBanner error={metaError} />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Main Technical Scanner */}
        <section className="space-y-3 xl:col-span-8">
          <div className="panel p-3.5 text-xs space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1 font-bold uppercase tracking-wider text-ink-secondary">
                Scanner Conditions
                <HelpTip topic="scanner_presets" />
              </span>
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => applyPreset("OVERSOLD")}
                  className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] hover:border-brand/50"
                >
                  RSI &lt; 35 Bounce
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset("MOMENTUM")}
                  className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] hover:border-brand/50"
                >
                  EMA20 + RVOL &ge; 1.2×
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset("MACD")}
                  className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] hover:border-brand/50"
                >
                  MACD Bullish
                </button>
                <button
                  type="button"
                  onClick={() => applyPreset("CLEAR")}
                  className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] text-ink-muted hover:text-ink-primary"
                >
                  Reset Filters
                </button>
              </div>
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-[10px] text-ink-muted">
                  NSE Universe Symbols
                </label>
                <HelpTip topic="scanner_universe" />
              </div>
              <input
                type="text"
                aria-label="NSE universe symbols"
                value={symbolsInput}
                onChange={(e) => setSymbolsInput(e.target.value)}
                className="input-terminal font-mono w-full px-2.5 py-1.5 uppercase"
              />
            </div>

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">
                    Timeframe
                  </label>
                  <HelpTip topic="scanner_timeframe" />
                </div>
                <select
                  aria-label="Scan timeframe"
                  value={timeframe}
                  onChange={(e) => setTimeframe(e.target.value)}
                  className="input-terminal w-full px-2 py-1.5"
                >
                  <option value="1d">1d (Daily)</option>
                  <option value="1wk">1wk (Weekly)</option>
                  <option value="1mo">1mo (Monthly)</option>
                  <option value="1h">1h</option>
                  <option value="15m">15m</option>
                </select>
              </div>
              <div>
                <label className="mb-1 flex items-center text-[10px] text-ink-muted">
                  RSI Below <ExplainBadge topic="rsi" />
                </label>
                <input
                  type="number"
                  aria-label="RSI below"
                  placeholder="e.g. 35"
                  value={rsiBelow}
                  onChange={(e) => setRsiBelow(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">
                    RSI Above
                  </label>
                  <HelpTip topic="scanner_rsi_above" />
                </div>
                <input
                  type="number"
                  aria-label="RSI above"
                  placeholder="e.g. 55"
                  value={rsiAbove}
                  onChange={(e) => setRsiAbove(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
              <div>
                <label className="mb-1 flex items-center text-[10px] text-ink-muted">
                  Trend EMA20 <ExplainBadge topic="ema" />
                </label>
                <select
                  aria-label="Trend relative to EMA20"
                  value={aboveEma20}
                  onChange={(e) =>
                    setAboveEma20(e.target.value as "ANY" | "TRUE" | "FALSE")
                  }
                  className="input-terminal w-full px-2 py-1.5"
                >
                  <option value="ANY">Any</option>
                  <option value="TRUE">Above EMA20</option>
                  <option value="FALSE">Below EMA20</option>
                </select>
              </div>
              <div>
                <label className="mb-1 flex items-center text-[10px] text-ink-muted">
                  Min Rel Vol <ExplainBadge topic="rel_volume" />
                </label>
                <input
                  type="number"
                  aria-label="Minimum relative volume"
                  step="0.1"
                  placeholder="e.g. 1.2"
                  value={minRelVol}
                  onChange={(e) => setMinRelVol(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <span className="inline-flex items-center gap-1">
                <label className="inline-flex items-center gap-2 text-xs text-ink-secondary cursor-pointer">
                  <input
                    type="checkbox"
                    checked={macdBullishOnly}
                    onChange={(e) => setMacdBullishOnly(e.target.checked)}
                    className="rounded border-subtle bg-elevated accent-brand"
                  />
                  MACD Bullish Cross / Positive Histogram Only
                </label>
                <HelpTip topic="scanner_macd" />
              </span>

              <button
                type="button"
                onClick={() => void runScan()}
                disabled={scanning}
                className="inline-flex items-center gap-1.5 rounded bg-brand px-3.5 py-1.5 font-semibold text-slate-950 hover:opacity-90 disabled:opacity-50"
              >
                <RefreshCw className={cn("h-3.5 w-3.5", scanning && "animate-spin")} />
                {scanning ? "Scanning NSE..." : "Run Scanner"}
              </button>
            </div>
          </div>

          {/* Scanner Hits Table */}
          <div className="panel overflow-hidden p-3.5">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                Scanner Results ({hits.length})
                <HelpTip topic="scanner_results" />
              </h2>
              <span className="text-[10px] text-ink-muted">
                Click any ticker to trade in Desk
              </span>
            </div>

            {hits.length === 0 ? (
              <div className="py-10 text-center text-xs text-ink-muted">
                {scanning
                  ? "Evaluating NSE technical indicators..."
                  : "No tickers matched all active filter criteria."}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                      <th className="py-2 pr-2">Symbol</th>
                      <th className="py-2 px-2 text-right">LTP / Chg</th>
                      <th className="py-2 px-2 text-right">RSI(14)</th>
                      <th className="py-2 px-2 text-right">EMA20 / 50</th>
                      <th className="py-2 px-2 text-right">RVOL</th>
                      <th className="py-2 px-2">MACD & Trend</th>
                      <th className="py-2 px-2">Feed</th>
                      <th className="py-2 pl-2 text-right">Trade</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/60">
                    {hits.map((hit) => {
                      const chg = toNum(hit.change_pct);
                      return (
                        <tr key={hit.symbol} className="hover:bg-elevated/40">
                          <td className="py-2 pr-2">
                            <div className="font-mono font-bold text-ink-primary">
                              {hit.symbol}
                            </div>
                            <div className="text-[10px] text-ink-muted">
                              {hit.sector}
                            </div>
                          </td>
                          <td className="num-mono py-2 px-2 text-right">
                            <div>{formatINR(hit.last_price)}</div>
                            <div
                              className={cn(
                                "text-[10px]",
                                chg >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatPct(chg)}
                            </div>
                          </td>
                          <td className="num-mono py-2 px-2 text-right font-semibold">
                            {hit.rsi14 ? toNum(hit.rsi14).toFixed(1) : "—"}
                          </td>
                          <td className="num-mono py-2 px-2 text-right text-[11px]">
                            <div className="text-sky-700 dark:text-sky-400">
                              {hit.ema20 ? toNum(hit.ema20).toFixed(1) : "—"}
                            </div>
                            <div className="text-warn">
                              {hit.ema50 ? toNum(hit.ema50).toFixed(1) : "—"}
                            </div>
                          </td>
                          <td className="num-mono py-2 px-2 text-right">
                            {hit.rel_volume ? `${toNum(hit.rel_volume).toFixed(2)}x` : "—"}
                          </td>
                          <td className="py-2 px-2 text-[11px]">
                            <div className="font-medium text-ink-primary">
                              {hit.trend_label}
                            </div>
                            <div className="text-[10px] text-ink-muted">
                              {hit.macd_signal_state}
                            </div>
                          </td>
                          <td className="py-2 px-2">
                            <FreshnessBadge tier={hit.freshness_tier} compact />
                            <div className="mt-0.5 text-[9px] text-ink-muted">
                              {formatDateTimeIST(hit.as_of, { dateOnly: true })}
                            </div>
                          </td>
                          <td className="py-2 pl-2 text-right">
                            <Link
                              href={`/desk?symbol=${encodeURIComponent(hit.symbol)}`}
                              className="rounded border border-brand/40 bg-brand/10 px-2 py-1 text-[10px] font-semibold text-brand hover:bg-brand/20"
                            >
                              Trade →
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>

        {/* Right Rail: Custom Watchlists & Price/RSI Alerts */}
        <section className="space-y-4 xl:col-span-4">
          {/* Custom Watchlists */}
          <div className="panel p-3.5 text-xs space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-ink-secondary">
                <Bookmark className="h-3.5 w-3.5 text-brand" />
                Watchlists
                <HelpTip topic="scanner_watchlist_add" />
              </h2>
              {watchlists.length > 0 && (
                <select
                  aria-label="Select watchlist"
                  value={selectedWlId}
                  onChange={(e) => setSelectedWlId(e.target.value)}
                  className="input-terminal px-2 py-1 text-[11px]"
                >
                  {watchlists.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <form onSubmit={handleCreateWatchlist} className="flex gap-1.5">
              <input
                type="text"
                aria-label="New watchlist name"
                value={newWatchlistName}
                onChange={(e) => setNewWatchlistName(e.target.value)}
                placeholder="New watchlist name..."
                className="input-terminal flex-1 px-2.5 py-1.5"
              />
              <button
                type="submit"
                disabled={savingMeta}
                className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1.5 font-medium hover:border-brand/50"
              >
                <Plus className="h-3.5 w-3.5" />
                Create
              </button>
            </form>

            {activeWatchlist && (
              <>
                <form onSubmit={handleAddWatchlistItem} className="flex gap-1.5">
                  <input
                    type="text"
                    aria-label="Watchlist symbol"
                    value={addWlSymbol}
                    onChange={(e) => setAddWlSymbol(e.target.value)}
                    placeholder="Symbol (e.g. SBIN)"
                    className="input-terminal w-28 px-2 py-1 uppercase"
                    required
                  />
                  <input
                    type="text"
                    aria-label="Watchlist note"
                    value={addWlNotes}
                    onChange={(e) => setAddWlNotes(e.target.value)}
                    placeholder="Note..."
                    className="input-terminal flex-1 px-2 py-1"
                  />
                  <button
                    type="submit"
                    disabled={savingMeta}
                    className="rounded bg-brand px-2.5 py-1 font-semibold text-slate-950"
                  >
                    Add
                  </button>
                </form>

                <div className="space-y-1.5 max-h-48 overflow-y-auto">
                  {(activeWatchlist.items ?? []).length === 0 ? (
                    <div className="py-4 text-center text-[11px] text-ink-muted">
                      Watchlist is empty.
                    </div>
                  ) : (
                    activeWatchlist.items.map((item) => {
                      const sym =
                        typeof item === "string" ? item : item.symbol;
                      const notes =
                        typeof item === "string" ? "" : item.notes;
                      return (
                        <div
                          key={sym}
                          className="flex items-center justify-between rounded border border-subtle bg-elevated/50 px-2.5 py-1.5"
                        >
                          <div className="min-w-0">
                            <Link
                              href={`/desk?symbol=${encodeURIComponent(sym)}`}
                              className="font-mono font-semibold text-ink-primary hover:text-brand"
                            >
                              {sym}
                            </Link>
                            {notes && (
                              <div className="truncate text-[10px] text-ink-muted">
                                {notes}
                              </div>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() =>
                              void handleRemoveWatchlistItem(
                                activeWatchlist.id,
                                sym
                              )
                            }
                            className="text-ink-muted hover:text-bear"
                            title="Remove"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              </>
            )}
          </div>

          {/* Price & RSI Alerts */}
          <div className="panel p-3.5 text-xs space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-ink-secondary">
                <Bell className="h-3.5 w-3.5 text-warn" />
                Price & RSI Alerts
              </h2>
              <span className="inline-flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => void handleEvaluateAlerts()}
                  disabled={savingMeta || alerts.length === 0}
                  className="rounded border border-subtle bg-elevated px-2 py-0.5 text-[10px] hover:border-brand/50 disabled:opacity-50"
                >
                  Check Now
                </button>
                <HelpTip topic="scanner_alerts_check" />
              </span>
            </div>

            <form onSubmit={handleCreateAlert} className="space-y-2">
              <div className="grid grid-cols-3 gap-1.5">
                <input
                  type="text"
                  aria-label="Alert symbol"
                  value={alertSymbol}
                  onChange={(e) => setAlertSymbol(e.target.value)}
                  placeholder="SYMBOL"
                  className="input-terminal px-2 py-1.5 uppercase"
                  required
                />
                <select
                  aria-label="Alert exchange"
                  value={alertExchange}
                  onChange={(e) => setAlertExchange(e.target.value as Exchange)}
                  className="input-terminal px-2 py-1.5"
                >
                  <option value="NSE">NSE</option>
                  <option value="BSE">BSE</option>
                </select>
                <div className="flex min-w-0 items-center gap-1">
                  <select
                    aria-label="Alert condition"
                    value={alertCondition}
                    onChange={(e) =>
                      setAlertCondition(e.target.value as AlertCondition)
                    }
                    className="input-terminal min-w-0 flex-1 px-2 py-1.5"
                  >
                    <option value="ABOVE">Price &gt;=</option>
                    <option value="BELOW">Price &lt;=</option>
                    <option value="RSI_BELOW">RSI &lt;=</option>
                    <option value="RSI_ABOVE">RSI &gt;=</option>
                  </select>
                  <HelpTip topic="scanner_alert_condition" />
                </div>
              </div>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  aria-label="Alert threshold"
                  step="0.05"
                  value={alertThreshold}
                  onChange={(e) => setAlertThreshold(e.target.value)}
                  placeholder="Threshold value"
                  className="input-terminal num-mono flex-1 px-2.5 py-1.5"
                  required
                />
                <button
                  type="submit"
                  disabled={savingMeta}
                  className="rounded bg-brand px-3 py-1.5 font-semibold text-slate-950"
                >
                  Set Alert
                </button>
              </div>
            </form>

            <div className="space-y-1.5 max-h-56 overflow-y-auto">
              {alerts.length === 0 ? (
                <div className="py-4 text-center text-[11px] text-ink-muted">
                  No active price/RSI alerts configured.
                </div>
              ) : (
                alerts.map((al) => {
                  const isTriggered = Boolean(
                    al.triggered || al.triggered_at || al.is_active === false
                  );
                  return (
                  <div
                    key={al.id}
                    className={cn(
                      "flex items-center justify-between rounded border px-2.5 py-2",
                      isTriggered
                        ? "border-amber-500/50 bg-amber-500/10"
                        : "border-subtle bg-elevated/40"
                    )}
                  >
                    <div>
                      <div className="flex items-center gap-1.5 font-mono font-semibold">
                        <span>{al.symbol}</span>
                        <span className="text-[10px] text-brand">
                          {al.condition} {toNum(al.threshold)}
                        </span>
                        {isTriggered && (
                          <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[9px] text-warn">
                            TRIGGERED
                          </span>
                        )}
                      </div>
                      {al.triggered_at && (
                        <div className="text-[10px] text-warn/80">
                          Triggered: {formatDateTimeIST(al.triggered_at)}
                        </div>
                      )}
                      {al.message && (
                        <div className="text-[10px] text-ink-muted">{al.message}</div>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteAlert(al.id)}
                      className="text-ink-muted hover:text-bear"
                      title="Delete alert"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  );
                })
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
