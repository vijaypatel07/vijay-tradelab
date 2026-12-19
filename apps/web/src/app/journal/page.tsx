"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  ImagePlus,
  Layers,
  List,
  Plus,
  Star,
  Tag,
  X,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { HelpTip } from "@/components/HelpTip";
import { SideBadge } from "@/components/FreshnessBadge";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  downloadCSV,
  formatDateTimeIST,
  formatINR,
  formatSignedINR,
  toNum,
} from "@/lib/format";
import { isSupabaseConfigured, uploadJournalScreenshot } from "@/lib/supabase";
import type {
  EmotionalState,
  JournalEntryRecord,
  OrderSide,
  StrategyCategory,
  StrategyRecord,
} from "@/types/api";

const EMOTIONS: EmotionalState[] = [
  "CALM",
  "CONFIDENT",
  "FOMO",
  "FEARFUL",
  "REVENGE",
  "HESITANT",
];

const COMMON_MISTAKE_TAGS = [
  "A+ Execution",
  "FOMO Entry",
  "Moved Stop Loss",
  "Premature Exit",
  "Revenge Trade",
  "Overtrading",
  "Ignored Risk Guard",
  "Rule Violation",
];

const CATEGORIES: StrategyCategory[] = [
  "SWING",
  "INTRADAY",
  "POSITIONAL",
  "MOMENTUM",
  "MEAN_REVERSION",
];

function toIstDateKey(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(d);
}

export default function JournalPlaybookPage() {
  const { activePortfolioId } = useWorkspace();

  const [tab, setTab] = useState<"JOURNAL" | "PLAYBOOK">("JOURNAL");
  const [journalView, setJournalView] = useState<"LIST" | "CALENDAR">("LIST");
  const [calendarMonth, setCalendarMonth] = useState<string>(() =>
    toIstDateKey(new Date().toISOString()).slice(0, 7)
  );
  const [selectedCalDate, setSelectedCalDate] = useState<string | null>(null);
  const [entries, setEntries] = useState<JournalEntryRecord[]>([]);
  const [strategies, setStrategies] = useState<StrategyRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Filters
  const [symbolFilter, setSymbolFilter] = useState("");
  const [emotionFilter, setEmotionFilter] = useState<string>("ALL");
  const [strategyFilter, setStrategyFilter] = useState<string>("ALL");
  const [tagFilter, setTagFilter] = useState<string>("ALL");

  // Slide-over Reflection Drawer
  const [selectedEntry, setSelectedEntry] = useState<JournalEntryRecord | null>(null);
  const [drawerStrategyId, setDrawerStrategyId] = useState<string>("");
  const [drawerThesis, setDrawerThesis] = useState<string>("");
  const [drawerEntryReason, setDrawerEntryReason] = useState<string>("");
  const [drawerExitReason, setDrawerExitReason] = useState<string>("");
  const [drawerRiskFactors, setDrawerRiskFactors] = useState<string>("");
  const [drawerMarketConds, setDrawerMarketConds] = useState<string>("");
  const [drawerHorizonMonths, setDrawerHorizonMonths] = useState<string>("");
  const [drawerReflection, setDrawerReflection] = useState<string>("");
  const [drawerEmotion, setDrawerEmotion] = useState<EmotionalState>("CALM");
  const [drawerConviction, setDrawerConviction] = useState<number>(3);
  const [drawerTags, setDrawerTags] = useState<string[]>([]);
  const [customTagInput, setCustomTagInput] = useState("");
  const [drawerScreenshots, setDrawerScreenshots] = useState<string[]>([]);
  const [newScreenshotPath, setNewScreenshotPath] = useState("");
  const [savingDrawer, setSavingDrawer] = useState(false);
  const [uploadingFile, setUploadingFile] = useState(false);

  // New Manual Entry Modal
  const [newEntryOpen, setNewEntryOpen] = useState(false);
  const [newSymbol, setNewSymbol] = useState("RELIANCE");
  const [newSide, setNewSide] = useState<OrderSide>("BUY");
  const [newEntryPrice, setNewEntryPrice] = useState("");
  const [newExitPrice, setNewExitPrice] = useState("");
  const [newNetPnl, setNewNetPnl] = useState("");
  const [newHorizonMonths, setNewHorizonMonths] = useState("6");
  const [newEntryReason, setNewEntryReason] = useState("");
  const [newRiskFactors, setNewRiskFactors] = useState("");
  const [newMarketConds, setNewMarketConds] = useState("");
  const [newThesis, setNewThesis] = useState("");
  const [newEmotion, setNewEmotion] = useState<EmotionalState>("CALM");
  const [newConviction, setNewConviction] = useState(4);
  const [creatingEntry, setCreatingEntry] = useState(false);

  // Strategy Playbook Creator
  const [stratName, setStratName] = useState("");
  const [stratCategory, setStratCategory] = useState<StrategyCategory>("SWING");
  const [stratRR, setStratRR] = useState("2.0");
  const [stratTimeframe, setStratTimeframe] = useState("1d");
  const [stratRules, setStratRules] = useState("");
  const [creatingStrat, setCreatingStrat] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [jList, sList] = await Promise.all([
        quantApi.listJournalEntries(
          activePortfolioId ? { portfolio_id: activePortfolioId } : undefined
        ),
        quantApi.listStrategies(),
      ]);
      setEntries(jList);
      setStrategies(sList);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [activePortfolioId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  function openDrawer(entry: JournalEntryRecord) {
    setSelectedEntry(entry);
    setDrawerStrategyId(entry.strategy_id ?? "");
    setDrawerThesis(entry.thesis ?? "");
    setDrawerEntryReason(entry.entry_reason ?? "");
    setDrawerExitReason(entry.exit_reason ?? "");
    setDrawerRiskFactors(entry.risk_factors ?? "");
    setDrawerMarketConds(entry.market_conditions ?? "");
    setDrawerHorizonMonths(
      entry.intended_holding_months ? String(entry.intended_holding_months) : ""
    );
    setDrawerReflection(entry.exit_reflection ?? "");
    setDrawerEmotion(entry.emotional_state ?? "CALM");
    setDrawerConviction(entry.conviction ?? 3);
    setDrawerTags(entry.mistake_tags ?? []);
    setDrawerScreenshots(entry.screenshot_paths ?? []);
  }

  async function handleSaveDrawer(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedEntry) return;
    setSavingDrawer(true);
    setError(null);
    try {
      const updated = await quantApi.updateJournalEntry(selectedEntry.id, {
        strategy_id: drawerStrategyId || null,
        thesis: drawerThesis.trim(),
        entry_reason: drawerEntryReason.trim(),
        exit_reason: drawerExitReason.trim(),
        risk_factors: drawerRiskFactors.trim(),
        market_conditions: drawerMarketConds.trim(),
        intended_holding_months:
          drawerHorizonMonths.trim() && Number(drawerHorizonMonths) >= 1
            ? Number(drawerHorizonMonths)
            : null,
        exit_reflection: drawerReflection,
        emotional_state: drawerEmotion,
        conviction: drawerConviction,
        mistake_tags: drawerTags,
        screenshot_paths: drawerScreenshots,
      });
      setEntries((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
      setSelectedEntry(updated);
      setNotice(`Saved journal reflection for ${updated.symbol}.`);
    } catch (err) {
      setError(err);
    } finally {
      setSavingDrawer(false);
    }
  }

  async function handleScreenshotUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file || !selectedEntry) return;
    setUploadingFile(true);
    const res = await uploadJournalScreenshot(file, selectedEntry.id);
    setUploadingFile(false);
    if (res.error) {
      setError(res.error);
      return;
    }
    if (res.path) {
      setDrawerScreenshots((prev) => [...prev, res.path!]);
      setNotice("Screenshot uploaded to Supabase Storage. Click Save Reflection to link.");
    }
  }

  async function handleCreateEntry(e: React.FormEvent) {
    e.preventDefault();
    if (!activePortfolioId) {
      setError("Select or create a portfolio first.");
      return;
    }
    setCreatingEntry(true);
    setError(null);
    try {
      const created = await quantApi.createJournalEntry({
        portfolio_id: activePortfolioId,
        symbol: newSymbol.trim().toUpperCase(),
        side: newSide,
        entry_price: newEntryPrice ? Number(newEntryPrice) : null,
        exit_price: newExitPrice ? Number(newExitPrice) : null,
        realized_net_pnl: newNetPnl ? Number(newNetPnl) : null,
        intended_holding_months:
          newHorizonMonths.trim() && Number(newHorizonMonths) >= 1
            ? Number(newHorizonMonths)
            : null,
        conviction: newConviction,
        emotional_state: newEmotion,
        thesis: newThesis.trim(),
        entry_reason: newEntryReason.trim(),
        risk_factors: newRiskFactors.trim(),
        market_conditions: newMarketConds.trim(),
      });
      setEntries((prev) => [created, ...prev]);
      setNewEntryOpen(false);
      setNewThesis("");
      setNewEntryReason("");
      setNewRiskFactors("");
      setNewMarketConds("");
      setNotice(`Journal entry logged for ${created.symbol}.`);
    } catch (err) {
      setError(err);
    } finally {
      setCreatingEntry(false);
    }
  }

  async function handleCreateStrategy(e: React.FormEvent) {
    e.preventDefault();
    if (!stratName.trim()) return;
    setCreatingStrat(true);
    setError(null);
    try {
      const created = await quantApi.createStrategy({
        name: stratName.trim(),
        category: stratCategory,
        target_rr: Number(stratRR) || 2.0,
        default_timeframe: stratTimeframe,
        rules_markdown: stratRules.trim(),
      });
      setStrategies((prev) => [created, ...prev]);
      setStratName("");
      setStratRules("");
      setNotice(`Playbook "${created.name}" created.`);
    } catch (err) {
      setError(err);
    } finally {
      setCreatingStrat(false);
    }
  }

  const strategyNameMap = useMemo(() => {
    const m = new Map<string, string>();
    strategies.forEach((s) => m.set(s.id, s.name));
    return m;
  }, [strategies]);

  const allMistakeTags = useMemo(() => {
    const s = new Set<string>(COMMON_MISTAKE_TAGS);
    entries.forEach((e) => (e.mistake_tags ?? []).forEach((t) => s.add(t)));
    return Array.from(s);
  }, [entries]);

  const filteredEntries = useMemo(() => {
    return entries.filter((e) => {
      if (
        symbolFilter &&
        !e.symbol.toUpperCase().includes(symbolFilter.trim().toUpperCase())
      ) {
        return false;
      }
      if (emotionFilter !== "ALL" && e.emotional_state !== emotionFilter) {
        return false;
      }
      if (strategyFilter !== "ALL" && e.strategy_id !== strategyFilter) {
        return false;
      }
      if (tagFilter !== "ALL" && !(e.mistake_tags ?? []).includes(tagFilter)) {
        return false;
      }
      return true;
    });
  }, [entries, symbolFilter, emotionFilter, strategyFilter, tagFilter]);

  const journalStats = useMemo(() => {
    const count = filteredEntries.length;
    const totalPnl = filteredEntries.reduce(
      (acc, e) => acc + toNum(e.realized_net_pnl, 0),
      0
    );
    const avgConv =
      count > 0
        ? filteredEntries.reduce((acc, e) => acc + (e.conviction ?? 3), 0) / count
        : 0;
    const emoCounts = new Map<string, number>();
    filteredEntries.forEach((e) => {
      const k = e.emotional_state || "CALM";
      emoCounts.set(k, (emoCounts.get(k) ?? 0) + 1);
    });
    let topEmotion = "—";
    let maxC = 0;
    emoCounts.forEach((c, k) => {
      if (c > maxC) {
        maxC = c;
        topEmotion = k;
      }
    });
    return { count, totalPnl, avgConv, topEmotion };
  }, [filteredEntries]);

  function handleExportCsv() {
    downloadCSV(
      `vijay-tradelab-journal-${new Date().toISOString().slice(0, 10)}.csv`,
      [
        "ID",
        "Created_IST",
        "Symbol",
        "Side",
        "Strategy",
        "Entry_Price",
        "Exit_Price",
        "R_Multiple",
        "Realized_Net_PnL_INR",
        "Conviction",
        "Emotional_State",
        "Mistake_Tags",
        "Thesis",
        "Exit_Reflection",
      ],
      filteredEntries.map((e) => [
        e.id,
        formatDateTimeIST(e.created_at),
        e.symbol,
        e.side,
        e.strategy_id ? strategyNameMap.get(e.strategy_id) ?? e.strategy_id : "",
        e.entry_price ?? "",
        e.exit_price ?? "",
        e.r_multiple ?? "",
        e.realized_net_pnl ?? "",
        e.conviction ?? "",
        e.emotional_state ?? "",
        (e.mistake_tags ?? []).join("; "),
        e.thesis ?? "",
        e.exit_reflection ?? "",
      ])
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-base font-bold text-ink-primary">
            Trading Journal & Strategy Playbook
          </h1>
          <p className="text-[11px] text-ink-muted">
            Log setup theses, review post-trade mistakes, quantify emotional bias & manage playbooks
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setTab("JOURNAL")}
              className={cn(
                "flex items-center gap-1.5 rounded px-3 py-1 font-medium",
                tab === "JOURNAL"
                  ? "bg-brand text-slate-950"
                  : "text-ink-secondary hover:text-ink-primary"
              )}
            >
              <BookOpen className="h-3.5 w-3.5" />
              Journal ({entries.length})
            </button>
            <button
              type="button"
              onClick={() => setTab("PLAYBOOK")}
              className={cn(
                "flex items-center gap-1.5 rounded px-3 py-1 font-medium",
                tab === "PLAYBOOK"
                  ? "bg-brand text-slate-950"
                  : "text-ink-secondary hover:text-ink-primary"
              )}
            >
              <Layers className="h-3.5 w-3.5" />
              Playbook ({strategies.length})
            </button>
          </div>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadData} />

      {notice && (
        <div className="flex items-center justify-between rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-bull">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4" />
            {notice}
          </span>
          <button type="button" onClick={() => setNotice(null)}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {tab === "JOURNAL" ? (
        <div className="space-y-4">
          {/* Summary Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="panel p-3">
              <div className="text-[11px] text-ink-muted">Filtered Entries</div>
              <div className="num-mono mt-0.5 text-base font-bold">{journalStats.count}</div>
            </div>
            <div className="panel p-3">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                <span>Logged Net P&L</span>
                <HelpTip topic="journal_net_pnl" />
              </div>
              <div
                className={cn(
                  "num-mono mt-0.5 text-base font-bold",
                  journalStats.totalPnl >= 0 ? "text-bull" : "text-bear"
                )}
              >
                {formatSignedINR(journalStats.totalPnl)}
              </div>
            </div>
            <div className="panel p-3">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                <span>Avg Conviction</span>
                <HelpTip topic="journal_avg_conviction" />
              </div>
              <div className="num-mono mt-0.5 text-base font-bold text-warn">
                {journalStats.avgConv.toFixed(1)} / 5
              </div>
            </div>
            <div className="panel p-3">
              <div className="flex items-center gap-1 text-[11px] text-ink-muted">
                <span>Dominant Emotion</span>
                <HelpTip topic="journal_dominant_emotion" />
              </div>
              <div className="mt-0.5 text-base font-bold text-ink-primary">
                {journalStats.topEmotion}
              </div>
            </div>
          </div>

          {/* Filter & Action Toolbar */}
          <div className="panel flex flex-wrap items-center justify-between gap-2 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={symbolFilter}
                onChange={(e) => setSymbolFilter(e.target.value)}
                placeholder="Filter Symbol..."
                className="input-terminal w-36 px-2.5 py-1.5"
              />
              <select
                aria-label="Filter journal by emotion"
                value={emotionFilter}
                onChange={(e) => setEmotionFilter(e.target.value)}
                className="input-terminal px-2.5 py-1.5"
              >
                <option value="ALL">All Emotions</option>
                {EMOTIONS.map((emo) => (
                  <option key={emo} value={emo}>
                    {emo}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter journal by strategy"
                value={strategyFilter}
                onChange={(e) => setStrategyFilter(e.target.value)}
                className="input-terminal px-2.5 py-1.5"
              >
                <option value="ALL">All Strategies</option>
                {strategies.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
              <select
                aria-label="Filter journal by mistake tag"
                value={tagFilter}
                onChange={(e) => setTagFilter(e.target.value)}
                className="input-terminal px-2.5 py-1.5"
              >
                <option value="ALL">All Mistake Tags</option>
                {allMistakeTags.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setJournalView("LIST")}
                  className={cn(
                    "inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium",
                    journalView === "LIST"
                      ? "bg-brand text-slate-950"
                      : "text-ink-secondary hover:text-ink-primary"
                  )}
                >
                  <List className="h-3 w-3" />
                  List
                </button>
                <button
                  type="button"
                  onClick={() => setJournalView("CALENDAR")}
                  className={cn(
                    "inline-flex items-center gap-1 rounded px-2.5 py-1 font-medium",
                    journalView === "CALENDAR"
                      ? "bg-brand text-slate-950"
                      : "text-ink-secondary hover:text-ink-primary"
                  )}
                >
                  <Calendar className="h-3 w-3" />
                  Calendar
                </button>
              </div>
              <HelpTip topic="journal_views" />
              <button
                type="button"
                onClick={handleExportCsv}
                className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1.5 font-medium text-ink-primary hover:border-brand/50"
              >
                <Download className="h-3.5 w-3.5" />
                Export CSV
              </button>
              <HelpTip topic="journal_export_csv" />
              <button
                type="button"
                onClick={() => setNewEntryOpen(true)}
                className="inline-flex items-center gap-1 rounded bg-brand px-3 py-1.5 font-semibold text-slate-950 hover:opacity-90"
              >
                <Plus className="h-3.5 w-3.5" />
                Log Entry
              </button>
            </div>
          </div>

          {journalView === "CALENDAR" && (() => {
            const [yStr, mStr] = calendarMonth.split("-");
            const year = Number(yStr) || new Date().getFullYear();
            const month = Number(mStr) || new Date().getMonth() + 1;
            const daysInMonth = new Date(year, month, 0).getDate();
            const firstWeekday = new Date(year, month - 1, 1).getDay();

            const byDate = new Map<string, { entries: JournalEntryRecord[]; pnl: number }>();
            for (const ent of filteredEntries) {
              const dk = toIstDateKey(ent.created_at);
              const prev = byDate.get(dk) ?? { entries: [], pnl: 0 };
              prev.entries.push(ent);
              prev.pnl += toNum(ent.realized_net_pnl, 0);
              byDate.set(dk, prev);
            }

            function shiftMonth(delta: number) {
              const d = new Date(year, month - 1 + delta, 1);
              setCalendarMonth(
                `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`
              );
              setSelectedCalDate(null);
            }

            const selectedDayItems = selectedCalDate
              ? byDate.get(selectedCalDate)?.entries ?? []
              : [];

            return (
              <div className="panel p-4 space-y-3 text-xs">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => shiftMonth(-1)}
                      className="rounded border border-subtle bg-elevated p-1 text-ink-secondary hover:text-ink-primary"
                    >
                      <ChevronLeft className="h-4 w-4" />
                    </button>
                    <h3 className="font-mono text-sm font-bold text-ink-primary">
                      {new Date(year, month - 1, 1).toLocaleString("en-IN", {
                        month: "long",
                        year: "numeric",
                      })}
                    </h3>
                    <button
                      type="button"
                      onClick={() => shiftMonth(1)}
                      className="rounded border border-subtle bg-elevated p-1 text-ink-secondary hover:text-ink-primary"
                    >
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  </div>
                  <span className="text-[11px] text-ink-muted">
                    Click any active date to inspect journal theses &amp; P&amp;L
                  </span>
                </div>

                <div className="grid grid-cols-7 gap-1.5 text-center text-[10px] font-semibold uppercase text-ink-muted">
                  {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((wd) => (
                    <div key={wd}>{wd}</div>
                  ))}
                </div>

                <div className="grid grid-cols-7 gap-1.5">
                  {Array.from({ length: firstWeekday }).map((_, idx) => (
                    <div key={`pad-${idx}`} className="h-16 rounded border border-transparent" />
                  ))}
                  {Array.from({ length: daysInMonth }).map((_, idx) => {
                    const dayNum = idx + 1;
                    const dateKey = `${year}-${String(month).padStart(2, "0")}-${String(dayNum).padStart(2, "0")}`;
                    const cell = byDate.get(dateKey);
                    const hasEntries = Boolean(cell && cell.entries.length > 0);
                    const isSelected = selectedCalDate === dateKey;
                    const pnlVal = cell?.pnl ?? 0;
                    return (
                      <button
                        key={dateKey}
                        type="button"
                        onClick={() => setSelectedCalDate(dateKey)}
                        className={cn(
                          "flex h-16 flex-col justify-between rounded-md border p-1.5 text-left transition",
                          isSelected
                            ? "border-brand bg-brand/15 ring-1 ring-brand"
                            : hasEntries && pnlVal > 0
                              ? "border-emerald-500/40 bg-emerald-500/10 hover:border-emerald-400"
                              : hasEntries && pnlVal < 0
                                ? "border-rose-500/40 bg-rose-500/10 hover:border-rose-400"
                                : hasEntries
                                  ? "border-sky-500/40 bg-sky-500/10 hover:border-sky-400"
                                  : "border-subtle/50 bg-elevated/30 hover:border-subtle"
                        )}
                      >
                        <span className="font-mono text-[10px] text-ink-muted">{dayNum}</span>
                        {cell && (
                          <div className="space-y-0.5 num-mono">
                            <div className="text-[9px] text-ink-primary">
                              {cell.entries.length} log{cell.entries.length > 1 ? "s" : ""}
                            </div>
                            {Math.abs(pnlVal) > 0 && (
                              <div
                                className={cn(
                                  "truncate text-[10px] font-bold",
                                  pnlVal >= 0 ? "text-bull" : "text-bear"
                                )}
                              >
                                {formatSignedINR(pnlVal)}
                              </div>
                            )}
                          </div>
                        )}
                      </button>
                    );
                  })}
                </div>

                {selectedCalDate && (
                  <div className="border-t border-subtle pt-3 space-y-2">
                    <div className="font-mono text-xs font-bold text-ink-primary">
                      Logs on {selectedCalDate} ({selectedDayItems.length})
                    </div>
                    {selectedDayItems.length === 0 ? (
                      <p className="text-ink-muted">No journal entries logged on {selectedCalDate}.</p>
                    ) : (
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {selectedDayItems.map((entry) => (
                          <button
                            key={entry.id}
                            type="button"
                            onClick={() => openDrawer(entry)}
                            className="rounded border border-subtle bg-elevated/60 p-2.5 text-left hover:border-brand/50"
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-mono font-bold text-ink-primary">
                                {entry.symbol} ({entry.side})
                              </span>
                              {entry.realized_net_pnl !== null &&
                                entry.realized_net_pnl !== undefined && (
                                  <span
                                    className={cn(
                                      "num-mono font-bold",
                                      toNum(entry.realized_net_pnl) >= 0
                                        ? "text-bull"
                                        : "text-bear"
                                    )}
                                  >
                                    {formatSignedINR(entry.realized_net_pnl)}
                                  </span>
                                )}
                            </div>
                            <p className="mt-1 line-clamp-2 text-[11px] text-ink-secondary">
                              {entry.thesis || entry.entry_reason || entry.exit_reflection || "Click to edit reflection"}
                            </p>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })()}

          {/* Journal Entries Table */}
          {journalView === "LIST" && (
          <div className="panel overflow-hidden p-3">
            {loading ? (
              <div className="py-10 text-center text-xs text-ink-muted">
                Loading journal entries...
              </div>
            ) : filteredEntries.length === 0 ? (
              <div className="py-10 text-center text-xs text-ink-muted">
                No matching journal entries. Trades placed on the Desk automatically
                capture pre-trade theses here.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-subtle text-[10px] uppercase tracking-wider text-ink-muted">
                      <th className="py-2 pr-2">Date (IST)</th>
                      <th className="py-2 px-2">Symbol</th>
                      <th className="py-2 px-2">Strategy</th>
                      <th className="py-2 px-2 text-right">Entry / Exit</th>
                      <th className="py-2 px-2 text-right">
                        R <ExplainBadge topic="r_multiple" />
                      </th>
                      <th className="py-2 px-2 text-right">Net P&L</th>
                      <th className="py-2 px-2">Psychology & Tags</th>
                      <th className="py-2 pl-2 text-right">Inspect</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-subtle/60">
                    {filteredEntries.map((entry) => {
                      const pnl = toNum(entry.realized_net_pnl, 0);
                      const hasPnl =
                        entry.realized_net_pnl !== null &&
                        entry.realized_net_pnl !== undefined;
                      return (
                        <tr
                          key={entry.id}
                          onClick={() => openDrawer(entry)}
                          className="cursor-pointer hover:bg-elevated/50"
                        >
                          <td className="py-2.5 pr-2 text-[11px] text-ink-muted">
                            {formatDateTimeIST(entry.created_at)}
                          </td>
                          <td className="py-2.5 px-2">
                            <div className="flex items-center gap-1.5">
                              <span className="font-semibold">{entry.symbol}</span>
                              <SideBadge side={entry.side} />
                            </div>
                            <div className="mt-0.5 max-w-[200px] truncate text-[10px] text-ink-muted">
                              {entry.thesis || "—"}
                            </div>
                          </td>
                          <td className="py-2.5 px-2 text-[11px] text-ink-secondary">
                            {entry.strategy_id
                              ? strategyNameMap.get(entry.strategy_id) ?? "Playbook"
                              : "Discretionary"}
                          </td>
                          <td className="num-mono py-2.5 px-2 text-right text-[11px]">
                            <div>{entry.entry_price ? formatINR(entry.entry_price) : "—"}</div>
                            <div className="text-ink-muted">
                              {entry.exit_price ? formatINR(entry.exit_price) : "Open"}
                            </div>
                          </td>
                          <td className="num-mono py-2.5 px-2 text-right font-semibold">
                            {entry.r_multiple !== null && entry.r_multiple !== undefined
                              ? `${toNum(entry.r_multiple).toFixed(2)}R`
                              : "—"}
                          </td>
                          <td className="num-mono py-2.5 px-2 text-right font-semibold">
                            {hasPnl ? (
                              <span
                                className={
                                  pnl >= 0 ? "text-bull" : "text-bear"
                                }
                              >
                                {formatSignedINR(pnl)}
                              </span>
                            ) : (
                              <span className="text-ink-muted">—</span>
                            )}
                          </td>
                          <td className="py-2.5 px-2">
                            <div className="flex flex-wrap items-center gap-1">
                              <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] text-ink-primary">
                                {entry.emotional_state} ({entry.conviction}★)
                              </span>
                              {(entry.mistake_tags ?? []).slice(0, 2).map((tag) => (
                                <span
                                  key={tag}
                                  className="rounded border border-rose-500/30 bg-rose-500/10 px-1.5 py-0.5 text-[10px] text-bear"
                                >
                                  {tag}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="py-2.5 pl-2 text-right">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                openDrawer(entry);
                              }}
                              className="rounded border border-subtle bg-elevated px-2 py-1 text-[10px] text-brand hover:border-brand/50"
                            >
                              Reflect
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          )}
        </div>
      ) : (
        /* Strategy Playbook Tab */
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <div className="panel p-4 lg:col-span-4">
            <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-ink-secondary">
              Create Strategy Playbook
            </h2>
            <form onSubmit={handleCreateStrategy} className="space-y-3 text-xs">
              <div>
                <label className="mb-1 block text-ink-secondary">Playbook Name</label>
                <input
                  type="text"
                  value={stratName}
                  onChange={(e) => setStratName(e.target.value)}
                  placeholder="e.g. VWAP Pullback Continuation"
                  className="input-terminal w-full px-3 py-1.5"
                  required
                />
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Category
                  </label>
                  <select
                    value={stratCategory}
                    onChange={(e) =>
                      setStratCategory(e.target.value as StrategyCategory)
                    }
                    className="input-terminal w-full px-2 py-1.5"
                  >
                    {CATEGORIES.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <div className="mb-1 flex items-center gap-1">
                    <label className="block text-[11px] text-ink-secondary">
                      Target R:R
                    </label>
                    <HelpTip topic="journal_playbook_rr" />
                  </div>
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    max="20"
                    value={stratRR}
                    onChange={(e) => setStratRR(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Timeframe
                  </label>
                  <select
                    value={stratTimeframe}
                    onChange={(e) => setStratTimeframe(e.target.value)}
                    className="input-terminal w-full px-2 py-1.5"
                  >
                    <option value="5m">5m</option>
                    <option value="15m">15m</option>
                    <option value="1h">1h</option>
                    <option value="1d">1d</option>
                  </select>
                </div>
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="block text-ink-secondary">
                    Entry / Stop / Exit Rules
                  </label>
                  <HelpTip topic="journal_playbook_rules" />
                </div>
                <textarea
                  rows={5}
                  value={stratRules}
                  onChange={(e) => setStratRules(e.target.value)}
                  placeholder="1. Price above EMA20 & EMA50&#10;2. Relative volume > 1.3x&#10;3. SL below swing low; trail 50% at 2R"
                  className="input-terminal w-full px-3 py-2"
                />
              </div>
              <button
                type="submit"
                disabled={creatingStrat}
                className="w-full rounded bg-brand py-2 font-semibold text-slate-950 hover:opacity-90 disabled:opacity-50"
              >
                {creatingStrat ? "Saving Playbook..." : "Save Playbook"}
              </button>
            </form>
          </div>

          <div className="space-y-3 lg:col-span-8">
            {strategies.length === 0 ? (
              <div className="panel p-8 text-center text-xs text-ink-muted">
                No strategy playbooks defined yet. Create your rules checklist on the left.
              </div>
            ) : (
              strategies.map((s) => (
                <div key={s.id} className="panel p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-bold text-ink-primary">{s.name}</h3>
                      <span className="rounded border border-brand/40 bg-brand/10 px-2 py-0.5 font-mono text-[10px] text-brand">
                        {s.category}
                      </span>
                    </div>
                    <div className="flex items-center gap-2 font-mono text-[11px] text-ink-secondary">
                      <span>Target {toNum(s.target_rr)}R</span>
                      <span>·</span>
                      <span>TF: {s.default_timeframe}</span>
                    </div>
                  </div>
                  <pre className="mt-2 whitespace-pre-wrap rounded bg-elevated/60 p-3 font-sans text-xs leading-relaxed text-ink-secondary">
                    {s.rules_markdown || "No written checklist yet."}
                  </pre>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Slide-Over Reflection Drawer */}
      {selectedEntry && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
          <div className="h-full w-full max-w-lg overflow-y-auto border-l border-subtle bg-surface p-5 shadow-2xl">
            <div className="mb-4 flex items-center justify-between border-b border-subtle pb-3">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold">{selectedEntry.symbol}</h2>
                  <SideBadge side={selectedEntry.side} />
                  {selectedEntry.order_id && (
                    <span className="font-mono text-[10px] text-ink-muted">
                      Order #{selectedEntry.order_id.slice(0, 8)}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-ink-muted">
                  Logged {formatDateTimeIST(selectedEntry.created_at)}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedEntry(null)}
                className="rounded p-1 text-ink-muted hover:bg-elevated hover:text-ink-primary"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="mb-4 grid grid-cols-3 gap-2 rounded-lg border border-subtle bg-elevated/60 p-3 text-xs num-mono">
              <div>
                <div className="text-[10px] text-ink-muted">Entry / Exit</div>
                <div className="font-semibold">
                  {selectedEntry.entry_price ? formatINR(selectedEntry.entry_price) : "—"}
                </div>
                <div className="text-[10px] text-ink-secondary">
                  Exit: {selectedEntry.exit_price ? formatINR(selectedEntry.exit_price) : "Open"}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-ink-muted">R-Multiple</div>
                <div className="font-bold text-brand">
                  {selectedEntry.r_multiple !== null &&
                  selectedEntry.r_multiple !== undefined
                    ? `${toNum(selectedEntry.r_multiple).toFixed(2)}R`
                    : "—"}
                </div>
              </div>
              <div>
                <div className="text-[10px] text-ink-muted">Net P&L</div>
                <div
                  className={cn(
                    "font-bold",
                    toNum(selectedEntry.realized_net_pnl) >= 0
                      ? "text-bull"
                      : "text-bear"
                  )}
                >
                  {selectedEntry.realized_net_pnl !== null &&
                  selectedEntry.realized_net_pnl !== undefined
                    ? formatSignedINR(selectedEntry.realized_net_pnl)
                    : "—"}
                </div>
              </div>
            </div>

            <div className="mb-4 rounded-lg border border-subtle bg-canvas p-3 text-xs">
              <div className="mb-1 text-[10px] font-semibold uppercase text-ink-muted">
                Pre-Trade Thesis
              </div>
              <p className="text-ink-secondary">
                {selectedEntry.thesis || "No initial thesis recorded."}
              </p>
            </div>

            <form onSubmit={handleSaveDrawer} className="space-y-3.5 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block font-medium text-ink-secondary">
                    Thesis / Setup Rationale
                  </label>
                  <input
                    type="text"
                    value={drawerThesis}
                    onChange={(e) => setDrawerThesis(e.target.value)}
                    placeholder="Core investment thesis..."
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <div className="mb-1 flex items-center gap-1">
                    <label className="flex items-center gap-1 font-medium text-ink-secondary">
                      <Clock className="h-3 w-3 text-brand" /> Horizon (Months)
                    </label>
                    <HelpTip topic="journal_horizon" />
                  </div>
                  <input
                    type="number"
                    min="1"
                    max="120"
                    value={drawerHorizonMonths}
                    onChange={(e) => setDrawerHorizonMonths(e.target.value)}
                    placeholder="e.g. 6"
                    className="input-terminal num-mono w-full px-2.5 py-1.5"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                    Reason for Entry
                  </label>
                  <input
                    type="text"
                    value={drawerEntryReason}
                    onChange={(e) => setDrawerEntryReason(e.target.value)}
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                    Reason for Exit
                  </label>
                  <input
                    type="text"
                    value={drawerExitReason}
                    onChange={(e) => setDrawerExitReason(e.target.value)}
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                    Risk Factors
                  </label>
                  <input
                    type="text"
                    value={drawerRiskFactors}
                    onChange={(e) => setDrawerRiskFactors(e.target.value)}
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] font-medium text-ink-secondary">
                    Market Conditions
                  </label>
                  <input
                    type="text"
                    value={drawerMarketConds}
                    onChange={(e) => setDrawerMarketConds(e.target.value)}
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block font-medium text-ink-secondary">
                  Strategy Playbook
                </label>
                <select
                  value={drawerStrategyId}
                  onChange={(e) => setDrawerStrategyId(e.target.value)}
                  className="input-terminal w-full px-2.5 py-1.5"
                >
                  <option value="">Discretionary / Unassigned</option>
                  {strategies.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1">
                  <span className="font-medium text-ink-secondary">Conviction Rating</span>
                  <HelpTip topic="journal_conviction" />
                </div>
                <div className="flex items-center gap-1">
                  {[1, 2, 3, 4, 5].map((star) => (
                    <button
                      key={star}
                      type="button"
                      onClick={() => setDrawerConviction(star)}
                      className="p-0.5"
                    >
                      <Star
                        className={cn(
                          "h-4 w-4",
                          star <= drawerConviction
                            ? "fill-amber-400 text-warn"
                            : "text-ink-muted"
                        )}
                      />
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="block font-medium text-ink-secondary">
                    Emotional State
                  </label>
                  <HelpTip topic="journal_emotion" />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {EMOTIONS.map((emo) => (
                    <button
                      key={emo}
                      type="button"
                      onClick={() => setDrawerEmotion(emo)}
                      className={cn(
                        "rounded border px-2 py-1 text-[11px] font-medium",
                        drawerEmotion === emo
                          ? "border-brand bg-brand/20 text-brand"
                          : "border-subtle bg-elevated text-ink-muted"
                      )}
                    >
                      {emo}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="mb-1 block font-medium text-ink-secondary">
                  Post-Trade Exit Reflection
                </label>
                <textarea
                  rows={4}
                  value={drawerReflection}
                  onChange={(e) => setDrawerReflection(e.target.value)}
                  placeholder="Did you follow your stop loss and playbook rules? What could improve next time?"
                  className="input-terminal w-full px-3 py-2"
                />
              </div>

              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="flex items-center gap-1 font-medium text-ink-secondary">
                    <Tag className="h-3.5 w-3.5" /> Mistake / Execution Tags
                  </label>
                  <HelpTip topic="journal_mistake_tags" />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {COMMON_MISTAKE_TAGS.map((tag) => {
                    const active = drawerTags.includes(tag);
                    return (
                      <button
                        key={tag}
                        type="button"
                        onClick={() =>
                          setDrawerTags((prev) =>
                            prev.includes(tag)
                              ? prev.filter((t) => t !== tag)
                              : [...prev, tag]
                          )
                        }
                        className={cn(
                          "rounded border px-2 py-0.5 text-[10px]",
                          active
                            ? tag === "A+ Execution"
                              ? "border-emerald-500/50 bg-emerald-500/15 text-bull"
                              : "border-rose-500/50 bg-rose-500/15 text-bear"
                            : "border-subtle bg-elevated text-ink-muted"
                        )}
                      >
                        {tag}
                      </button>
                    );
                  })}
                </div>
                <div className="mt-2 flex gap-1.5">
                  <input
                    type="text"
                    value={customTagInput}
                    onChange={(e) => setCustomTagInput(e.target.value)}
                    placeholder="Add custom tag..."
                    className="input-terminal flex-1 px-2.5 py-1 text-[11px]"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (!customTagInput.trim()) return;
                      const t = customTagInput.trim();
                      if (!drawerTags.includes(t)) {
                        setDrawerTags((prev) => [...prev, t]);
                      }
                      setCustomTagInput("");
                    }}
                    className="rounded border border-subtle bg-elevated px-2.5 py-1 text-[11px]"
                  >
                    Add
                  </button>
                </div>
              </div>

              {/* Screenshot Attachments */}
              <div className="rounded-lg border border-subtle bg-elevated/40 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5">
                    <span className="flex items-center gap-1.5 font-medium text-ink-secondary">
                      <ImagePlus className="h-3.5 w-3.5 text-brand" />
                      Chart Screenshot Metadata
                    </span>
                    <HelpTip topic="journal_screenshot_metadata" />
                  </div>
                  {isSupabaseConfigured() && (
                    <label className="cursor-pointer rounded border border-brand/40 bg-brand/10 px-2 py-0.5 text-[10px] font-semibold text-brand hover:bg-brand/20">
                      {uploadingFile ? "Uploading..." : "Upload to Storage"}
                      <input
                        type="file"
                        accept="image/*"
                        onChange={handleScreenshotUpload}
                        className="hidden"
                      />
                    </label>
                  )}
                </div>
                <div className="flex gap-1.5">
                  <input
                    type="text"
                    value={newScreenshotPath}
                    onChange={(e) => setNewScreenshotPath(e.target.value)}
                    placeholder="Object key or image ref (e.g. setups/reliance-15m.png)"
                    className="input-terminal flex-1 px-2.5 py-1 text-[11px]"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (!newScreenshotPath.trim()) return;
                      setDrawerScreenshots((prev) => [...prev, newScreenshotPath.trim()]);
                      setNewScreenshotPath("");
                    }}
                    className="rounded border border-subtle bg-canvas px-2.5 py-1 text-[11px]"
                  >
                    Attach
                  </button>
                </div>
                {drawerScreenshots.length > 0 && (
                  <ul className="space-y-1 text-[11px] font-mono text-ink-secondary">
                    {drawerScreenshots.map((p, idx) => (
                      <li
                        key={`${p}-${idx}`}
                        className="flex items-center justify-between rounded bg-canvas px-2 py-1"
                      >
                        <span className="truncate">{p}</span>
                        <button
                          type="button"
                          onClick={() =>
                            setDrawerScreenshots((prev) =>
                              prev.filter((_, i) => i !== idx)
                            )
                          }
                          className="text-bear hover:underline"
                        >
                          Remove
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setSelectedEntry(null)}
                  className="rounded border border-subtle px-3 py-1.5 text-ink-secondary"
                >
                  Close
                </button>
                <button
                  type="submit"
                  disabled={savingDrawer}
                  className="rounded bg-brand px-4 py-1.5 font-semibold text-slate-950 disabled:opacity-50"
                >
                  {savingDrawer ? "Saving..." : "Save Reflection"}
                </button>
                <HelpTip topic="journal_save_reflection" />
              </div>
            </form>
          </div>
        </div>
      )}

      {/* New Manual Journal Entry Modal */}
      {newEntryOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm">
          <div className="panel w-full max-w-md p-5 shadow-2xl">
            <div className="mb-3 flex items-center justify-between border-b border-subtle pb-2.5">
              <div className="flex items-center gap-1.5">
                <h3 className="text-sm font-semibold">Log Manual Journal Entry</h3>
                <HelpTip topic="journal_manual_entry" />
              </div>
              <button type="button" onClick={() => setNewEntryOpen(false)}>
                <X className="h-4 w-4 text-ink-muted" />
              </button>
            </div>
            <form onSubmit={handleCreateEntry} className="space-y-3 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-ink-secondary">Symbol</label>
                  <input
                    type="text"
                    value={newSymbol}
                    onChange={(e) => setNewSymbol(e.target.value)}
                    className="input-terminal w-full px-2.5 py-1.5 uppercase"
                    required
                  />
                </div>
                <div>
                  <label className="mb-1 block text-ink-secondary">Side</label>
                  <select
                    value={newSide}
                    onChange={(e) => setNewSide(e.target.value as OrderSide)}
                    className="input-terminal w-full px-2.5 py-1.5"
                  >
                    <option value="BUY">BUY</option>
                    <option value="SELL">SELL</option>
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Entry (₹)
                  </label>
                  <input
                    type="number"
                    step="0.05"
                    value={newEntryPrice}
                    onChange={(e) => setNewEntryPrice(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Exit (₹)
                  </label>
                  <input
                    type="number"
                    step="0.05"
                    value={newExitPrice}
                    onChange={(e) => setNewExitPrice(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Net P&L (₹)
                  </label>
                  <input
                    type="number"
                    step="0.05"
                    value={newNetPnl}
                    onChange={(e) => setNewNetPnl(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-ink-secondary">Emotion</label>
                  <select
                    value={newEmotion}
                    onChange={(e) => setNewEmotion(e.target.value as EmotionalState)}
                    className="input-terminal w-full px-2.5 py-1.5"
                  >
                    {EMOTIONS.map((emo) => (
                      <option key={emo} value={emo}>
                        {emo}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-ink-secondary">Conviction</label>
                  <select
                    value={newConviction}
                    onChange={(e) => setNewConviction(Number(e.target.value))}
                    className="input-terminal w-full px-2.5 py-1.5"
                  >
                    {[5, 4, 3, 2, 1].map((n) => (
                      <option key={n} value={n}>
                        {n} / 5 Stars
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Intended Horizon (Months)
                  </label>
                  <input
                    type="number"
                    min="1"
                    max="120"
                    value={newHorizonMonths}
                    onChange={(e) => setNewHorizonMonths(e.target.value)}
                    placeholder="e.g. 6"
                    className="input-terminal num-mono w-full px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Entry / Exit Reason
                  </label>
                  <input
                    type="text"
                    value={newEntryReason}
                    onChange={(e) => setNewEntryReason(e.target.value)}
                    placeholder="Breakout / Valuation / Earnings..."
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Risk Factors
                  </label>
                  <input
                    type="text"
                    value={newRiskFactors}
                    onChange={(e) => setNewRiskFactors(e.target.value)}
                    placeholder="Sector headwinds..."
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[11px] text-ink-secondary">
                    Market Conditions
                  </label>
                  <input
                    type="text"
                    value={newMarketConds}
                    onChange={(e) => setNewMarketConds(e.target.value)}
                    placeholder="Nifty trend, VIX..."
                    className="input-terminal w-full px-2.5 py-1.5"
                  />
                </div>
              </div>
              <div>
                <label className="mb-1 block text-ink-secondary">Thesis</label>
                <textarea
                  rows={3}
                  value={newThesis}
                  onChange={(e) => setNewThesis(e.target.value)}
                  className="input-terminal w-full px-3 py-2"
                  placeholder="Setup rationale..."
                />
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setNewEntryOpen(false)}
                  className="rounded border border-subtle px-3 py-1.5 text-ink-secondary"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingEntry}
                  className="rounded bg-brand px-4 py-1.5 font-semibold text-slate-950"
                >
                  {creatingEntry ? "Saving..." : "Log Entry"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
