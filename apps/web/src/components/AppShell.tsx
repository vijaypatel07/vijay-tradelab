"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Briefcase,
  CandlestickChart,
  Check,
  FlaskConical,
  Globe2,
  GripVertical,
  HelpCircle,
  History,
  Layers,
  LayoutDashboard,
  LineChart,
  Menu,
  Moon,
  Plus,
  Radar,
  RotateCcw,
  Search,
  Settings,
  ShieldAlert,
  SlidersHorizontal,
  Star,
  Sun,
  User,
  UserPlus,
  X,
} from "lucide-react";
import { AuthModal } from "@/components/AuthModal";
import { BrandLogo } from "@/components/BrandLogo";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { GlobalStockSearch } from "@/components/GlobalStockSearch";
import { PortfolioCreateModal } from "@/components/PortfolioCreateModal";
import { useWorkspace } from "@/context/WorkspaceContext";
import { cn } from "@/lib/cn";
import { formatCompactINR, formatPct } from "@/lib/format";
import { reorderItems, TAB_DEFINITIONS, type NavTabDefinition } from "@/lib/workspacePrefs";
import type { NavLayout } from "@/types/api";

const TAB_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  overview: LayoutDashboard,
  markets: Globe2,
  chart: LineChart,
  desk: CandlestickChart,
  holdings: Layers,
  history: History,
  watchlist: Star,
  portfolio: Briefcase,
  journal: BookOpen,
  backtest: FlaskConical,
  scanner: Radar,
  analytics: BarChart3,
  settings: Settings,
};

function AppShellInner({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeDeskSymbol =
    pathname.startsWith("/desk") && searchParams.get("symbol")
      ? searchParams.get("symbol")!.toUpperCase()
      : null;

  const {
    theme,
    toggleTheme,
    explainMode,
    toggleExplainMode,
    portfolios,
    activePortfolio,
    activePortfolioId,
    setActivePortfolioId,
    health,
    healthLoading,
    engineWaking,
    engineError,
    authMode,
    accountSessionKind,
    profile,
    preferences,
    prefsSaving,
    prefsSavedAt,
    updatePreferences,
    resetPreferences,
    authModalOpen,
    setAuthModalOpen,
    benchmarkQuote,
    marketStatus,
    alerts,
  } = useWorkspace();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [customizeOpen, setCustomizeOpen] = useState(false);

  // Drag state for primary module tabs
  const [dragTabId, setDragTabId] = useState<string | null>(null);
  const [overTabId, setOverTabId] = useState<string | null>(null);

  // Drag state for dynamic pinned stock tabs
  const [dragSym, setDragSym] = useState<string | null>(null);
  const [overSym, setOverSym] = useState<string | null>(null);
  const [pinInputOpen, setPinInputOpen] = useState(false);
  const [pinSymbolText, setPinSymbolText] = useState("");

  const orderedTabs = useMemo<NavTabDefinition[]>(() => {
    const byId = new Map(TAB_DEFINITIONS.map((t) => [t.id, t]));
    return preferences.tab_order
      .map((id) => byId.get(id))
      .filter((t): t is NavTabDefinition => Boolean(t));
  }, [preferences.tab_order]);

  const visibleTabs = useMemo(() => {
    const hidden = new Set(preferences.hidden_tabs);
    return orderedTabs.filter((t) => t.locked || !hidden.has(t.id));
  }, [orderedTabs, preferences.hidden_tabs]);

  const showTopTabs =
    preferences.nav_layout === "top_tabs" || preferences.nav_layout === "both";
  const showSidebar =
    preferences.nav_layout === "sidebar" || preferences.nav_layout === "both";
  const isComfortable = preferences.compact_density === "comfortable";
  const engineStarting = !health && (healthLoading || engineWaking);
  const engineOffline = Boolean(engineError && !engineStarting);

  function handleTabDrop(targetId: string) {
    if (dragTabId && dragTabId !== targetId) {
      const nextOrder = reorderItems(preferences.tab_order, dragTabId, targetId);
      void updatePreferences({ tab_order: nextOrder });
    }
    setDragTabId(null);
    setOverTabId(null);
  }

  function handleSymbolTabDrop(targetSymbol: string) {
    if (dragSym && dragSym !== targetSymbol) {
      const nextPinned = reorderItems(
        preferences.pinned_symbol_tabs,
        dragSym,
        targetSymbol
      );
      void updatePreferences({ pinned_symbol_tabs: nextPinned });
    }
    setDragSym(null);
    setOverSym(null);
  }

  function handlePinSymbolSubmit(e: React.FormEvent) {
    e.preventDefault();
    const sym = pinSymbolText.trim().toUpperCase().replace(/[^A-Z0-9&.-]/g, "");
    if (!sym) return;
    if (!preferences.pinned_symbol_tabs.includes(sym)) {
      void updatePreferences({
        pinned_symbol_tabs: [...preferences.pinned_symbol_tabs, sym].slice(0, 10),
      });
    }
    setPinSymbolText("");
    setPinInputOpen(false);
    router.push(`/desk?symbol=${encodeURIComponent(sym)}`);
  }

  function handleUnpinSymbol(sym: string) {
    void updatePreferences({
      pinned_symbol_tabs: preferences.pinned_symbol_tabs.filter((s) => s !== sym),
    });
  }

  function toggleTabVisibility(tabId: string) {
    if (tabId === "settings") return;
    const exists = preferences.hidden_tabs.includes(tabId);
    const nextHidden = exists
      ? preferences.hidden_tabs.filter((id) => id !== tabId)
      : [...preferences.hidden_tabs, tabId];
    void updatePreferences({ hidden_tabs: nextHidden });
  }

  const accountLabel = profile?.display_name || "Trader";
  const accountHandle = profile?.username
    ? `@${profile.username}`
    : accountSessionKind === "SUPABASE"
      ? profile?.email ?? "Cloud"
      : "Sandbox";

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink-primary">
      {/* Top Institutional Telemetry Bar */}
      <header className="no-print sticky top-0 z-40 border-b border-subtle bg-surface/90 backdrop-blur">
        <div className="flex h-auto min-h-14 flex-wrap items-center justify-between gap-2 px-3 py-1.5 xl:h-14 xl:flex-nowrap xl:py-0 lg:px-5">
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              className="rounded p-1.5 text-ink-secondary hover:bg-elevated lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileNavOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>

            <Link href="/" className="group flex shrink-0 items-center gap-2">
              <BrandLogo
                size={30}
                className="transition-transform duration-150 group-hover:scale-105"
              />
              <div className="leading-tight">
                <div className="text-sm font-bold tracking-tight text-ink-primary whitespace-nowrap">
                  Vijay TradeLab
                </div>
                <div className="hidden text-[9px] font-semibold uppercase tracking-[0.14em] text-ink-muted sm:block whitespace-nowrap">
                  Positional Terminal · ₹0 Sim
                </div>
              </div>
            </Link>

            {marketStatus && (
              <Link
                href="/markets"
                title={marketStatus.reason}
                className={cn(
                  "hidden items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition 2xl:inline-flex",
                  marketStatus.status === "OPEN"
                    ? "border-emerald-200/80 bg-emerald-50 text-emerald-700 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : marketStatus.status === "PRE_OPEN"
                      ? "border-amber-200/80 bg-amber-50 text-amber-700 dark:border-amber-800/70 dark:bg-amber-950/60 dark:text-amber-300"
                      : "border-subtle bg-elevated/80 text-ink-muted"
                )}
              >
                <span
                  className={cn(
                    "h-1.5 w-1.5 rounded-full",
                    marketStatus.status === "OPEN"
                      ? "bg-emerald-400 animate-pulse"
                      : marketStatus.status === "PRE_OPEN"
                        ? "bg-amber-400"
                        : "bg-slate-400"
                  )}
                />
                {marketStatus.status === "OPEN"
                  ? "NSE OPEN"
                  : marketStatus.status === "PRE_OPEN"
                    ? "PRE-OPEN"
                    : marketStatus.status === "POST_CLOSE"
                      ? "MARKET CLOSED"
                      : "MARKET CLOSED"}
              </Link>
            )}
          </div>

          {/* Global Stock & Index Command Search */}
          <div className="flex shrink-0 items-center">
            <GlobalStockSearch
              variant="palette"
              externalOpen={paletteOpen}
              onExternalOpenChange={setPaletteOpen}
            />
          </div>

          {/* Right Telemetry Controls */}
          <div className="flex w-full max-w-full flex-wrap items-center justify-between gap-1.5 xl:w-auto xl:shrink-0 xl:flex-nowrap xl:justify-end xl:gap-2">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              aria-label="Search NSE/BSE stocks"
              className="inline-flex h-7 w-7 items-center justify-center rounded border border-subtle bg-elevated text-ink-secondary hover:text-brand md:hidden"
            >
              <Search className="h-3.5 w-3.5" />
            </button>

            {benchmarkQuote && (
              <Link
                href="/chart?symbol=%5ENSEI"
                className="hidden items-center gap-1.5 rounded border border-subtle bg-elevated px-2 py-1 text-[11px] transition hover:border-brand/50 2xl:flex"
              >
                <span className="font-semibold text-ink-secondary">
                  {benchmarkQuote.symbol === "^NSEI" ? "NIFTY 50" : benchmarkQuote.symbol}
                </span>
                <span className="num-mono font-semibold text-ink-primary">
                  ₹{Number(benchmarkQuote.last_price).toLocaleString("en-IN")}
                </span>
                <span
                  className={cn(
                    "num-mono font-semibold",
                    Number(benchmarkQuote.change_pct) >= 0
                      ? "text-emerald-600 dark:text-emerald-400"
                      : "text-rose-600 dark:text-rose-400"
                  )}
                >
                  {formatPct(benchmarkQuote.change_pct)}
                </span>
                <FreshnessBadge tier={benchmarkQuote.freshness_tier} compact />
              </Link>
            )}

            {activePortfolio && (
              <Link
                href="/holdings"
                title={`Available Cash: ₹${Number(activePortfolio.cash_balance).toLocaleString("en-IN")}`}
                className="hidden items-center gap-1.5 rounded-full border border-emerald-200/80 bg-emerald-50 px-2.5 py-1 text-[11px] text-emerald-700 transition hover:border-emerald-400 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300 xl:inline-flex"
              >
                <Briefcase className="h-3 w-3" />
                <span className="num-mono font-semibold">
                  {formatCompactINR(activePortfolio.cash_balance)}
                </span>
              </Link>
            )}

            {/* Notifications Bell */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((v) => !v)}
                aria-label="Notifications and alerts"
                className="relative inline-flex h-7 w-7 items-center justify-center rounded border border-subtle bg-elevated text-ink-secondary hover:border-brand/50 hover:text-brand"
              >
                <Bell className="h-3.5 w-3.5" />
                {alerts.filter((a) => !a.is_active && a.triggered_at).length > 0 && (
                  <span className="absolute -right-1 -top-1 flex h-3.5 min-w-[14px] items-center justify-center rounded-full bg-amber-500 px-1 text-[9px] font-bold text-slate-950">
                    {alerts.filter((a) => !a.is_active && a.triggered_at).length}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 top-9 z-50 w-72 rounded-lg border border-subtle bg-surface p-3 shadow-2xl">
                  <div className="mb-2 flex items-center justify-between border-b border-subtle pb-1.5">
                    <span className="text-xs font-semibold text-ink-primary">
                      Notifications & Session
                    </span>
                    <button
                      type="button"
                      onClick={() => setNotifOpen(false)}
                      className="text-ink-muted hover:text-ink-primary"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="space-y-2 text-[11px]">
                    {marketStatus && (
                      <div className="rounded border border-subtle bg-elevated/70 p-2">
                        <div className="font-semibold text-ink-primary">
                          NSE Session: {marketStatus.status}
                        </div>
                        <div className="text-ink-muted">{marketStatus.reason}</div>
                      </div>
                    )}
                    {alerts.length === 0 ? (
                      <div className="py-2 text-center text-ink-muted">
                        No price or indicator alerts set yet.
                      </div>
                    ) : (
                      <div className="max-h-44 space-y-1.5 overflow-y-auto">
                        {alerts.slice(0, 6).map((al) => (
                          <div
                            key={al.id}
                            className="flex items-center justify-between rounded border border-subtle bg-elevated/60 px-2 py-1.5"
                          >
                            <div>
                              <span className="font-mono font-semibold text-ink-primary">
                                {al.symbol}
                              </span>{" "}
                              <span className="text-ink-muted">
                                {al.condition} {al.threshold}
                              </span>
                            </div>
                            <span
                              className={cn(
                                "rounded px-1.5 py-0.5 text-[9px] font-semibold",
                                al.is_active
                                  ? "bg-sky-500/15 text-sky-400"
                                  : "bg-emerald-500/15 text-emerald-400"
                              )}
                            >
                              {al.is_active ? "ACTIVE" : "TRIGGERED"}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                    <Link
                      href="/scanner"
                      onClick={() => setNotifOpen(false)}
                      className="block pt-1 text-center font-semibold text-brand hover:underline"
                    >
                      Manage Alerts & Scanner →
                    </Link>
                  </div>
                </div>
              )}
            </div>

            {/* Quant Engine Health Pill */}
            <div
              className={cn(
                "hidden items-center gap-1.5 rounded border px-2 py-1 text-[11px] sm:flex",
                engineOffline
                  ? "border-rose-500/40 bg-rose-500/10 text-rose-400"
                  : "border-subtle bg-elevated text-ink-secondary"
              )}
              title={
                engineOffline
                  ? engineError ?? undefined
                  : `DB: ${health?.db_mode ?? "..."} | Auth: ${health?.auth_mode ?? "..."} | Feed: ${health?.active_quote_provider ?? "..."}`
              }
            >
              <span
                className={cn(
                  "h-2 w-2 rounded-full",
                  engineOffline
                    ? "bg-rose-400"
                    : health
                      ? "bg-emerald-400"
                      : "bg-amber-400 animate-pulse"
                )}
              />
              <Activity className="h-3 w-3 opacity-80" />
              <span className="font-mono text-[10px]">
                {engineOffline
                  ? "ENGINE OFFLINE"
                  : health
                  ? `${health.active_quote_provider} · ${health.db_mode === "POSTGRES" ? "PG" : "LOCAL"}`
                  : engineStarting
                    ? "ENGINE STARTING"
                    : "..."}
              </span>
            </div>

            {/* Portfolio Switcher */}
            <div className="flex items-center gap-1">
              <select
                aria-label="Active portfolio"
                value={activePortfolioId}
                onChange={(e) => setActivePortfolioId(e.target.value)}
                className="input-terminal max-w-[150px] py-1 pl-2 pr-6 text-xs font-medium"
              >
                {portfolios.length === 0 ? (
                  <option value="">No portfolio</option>
                ) : (
                  portfolios.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.charge_profile})
                    </option>
                  ))
                )}
              </select>
              <button
                type="button"
                onClick={() => setCreateModalOpen(true)}
                title="Create new virtual portfolio"
                className="inline-flex h-7 w-7 items-center justify-center rounded border border-subtle bg-elevated text-ink-secondary hover:border-brand/50 hover:text-brand"
              >
                <Plus className="h-3.5 w-3.5" />
              </button>
            </div>

            {/* Account Switcher / Create Dedicated Account */}
            <button
              type="button"
              onClick={() => setAuthModalOpen(true)}
              title="Switch trader account or create dedicated account"
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition",
                accountSessionKind !== "LOCAL_SANDBOX"
                  ? "border-emerald-200/80 bg-emerald-50 text-emerald-700 hover:border-emerald-400 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
                  : "border-emerald-200/80 bg-emerald-50 text-emerald-700 hover:bg-emerald-100/70 dark:border-emerald-800/70 dark:bg-emerald-950/60 dark:text-emerald-300"
              )}
            >
              {accountSessionKind === "LOCAL_SANDBOX" ? (
                <UserPlus className="h-3.5 w-3.5" />
              ) : (
                <User className="h-3.5 w-3.5" />
              )}
              <span className="max-w-[95px] truncate">{accountLabel}</span>
              <span className="hidden font-mono text-[10px] opacity-75 md:inline">
                {accountHandle}
              </span>
            </button>

            {/* Beginner Explain Mode Toggle */}
            <button
              type="button"
              onClick={toggleExplainMode}
              title="Toggle beginner-friendly ? metric explanations (saved to account)"
              className={cn(
                "hidden items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium transition sm:inline-flex",
                explainMode
                  ? "border-brand/50 bg-brand/15 text-brand"
                  : "border-subtle bg-elevated text-ink-muted hover:text-ink-primary"
              )}
            >
              <HelpCircle className="h-3.5 w-3.5" />
              <span className="hidden md:inline">
                Explain: {explainMode ? "ON" : "OFF"}
              </span>
            </button>

            {/* Theme Toggle */}
            <button
              type="button"
              onClick={toggleTheme}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} theme (saved to account)`}
              aria-label="Toggle color theme"
              className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-subtle bg-surface px-2.5 text-xs font-medium text-ink-secondary transition hover:bg-elevated hover:text-ink-primary"
            >
              {theme === "dark" ? (
                <>
                  <Sun className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Light</span>
                </>
              ) : (
                <>
                  <Moon className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Dark</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Dynamic & Draggable Top Workspace Tabs Strip */}
        {showTopTabs && (
          <div className="relative flex items-center justify-between gap-2 border-t border-subtle bg-canvas/85 px-3 py-1.5 lg:px-4">
            <div className="flex flex-1 items-center gap-1 overflow-x-auto pb-0.5 sm:pb-0">
              {/* Primary Module Tabs (Draggable) */}
              {visibleTabs.map((item) => {
                const Icon = TAB_ICONS[item.id] ?? LayoutDashboard;
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname === item.href ||
                      (item.id === "desk" && pathname.startsWith("/desk") && !activeDeskSymbol);
                return (
                  <div
                    key={item.id}
                    draggable
                    onDragStart={(e) => {
                      setDragTabId(item.id);
                      e.dataTransfer.effectAllowed = "move";
                      e.dataTransfer.setData("text/plain", item.id);
                    }}
                    onDragOver={(e) => {
                      e.preventDefault();
                      if (dragTabId && dragTabId !== item.id) {
                        setOverTabId(item.id);
                      }
                    }}
                    onDragLeave={() => {
                      if (overTabId === item.id) setOverTabId(null);
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      handleTabDrop(item.id);
                    }}
                    onDragEnd={() => {
                      setDragTabId(null);
                      setOverTabId(null);
                    }}
                    title="Drag tab to reorder (automatically saved to your account)"
                    className={cn(
                      "group flex shrink-0 cursor-grab items-center rounded-full border px-3 py-1 text-xs font-medium transition active:cursor-grabbing",
                      active
                        ? "border-slate-900 bg-slate-900 text-white shadow-sm dark:border-emerald-600 dark:bg-emerald-600 dark:text-white"
                        : "border-subtle bg-surface text-ink-secondary hover:bg-elevated hover:text-ink-primary",
                      overTabId === item.id && "ring-2 ring-brand ring-offset-1 ring-offset-canvas",
                      dragTabId === item.id && "opacity-45"
                    )}
                  >
                    <GripVertical className="h-3 w-0 shrink-0 overflow-hidden opacity-0 transition-all group-hover:mr-1 group-hover:w-3 group-hover:opacity-75" />
                    <Link
                      href={item.href}
                      draggable={false}
                      className="flex items-center gap-1.5 whitespace-nowrap"
                    >
                      <Icon className="h-3.5 w-3.5 shrink-0" />
                      <span>{item.shortLabel}</span>
                    </Link>
                  </div>
                );
              })}

              {/* Divider before Dynamic Stock Quick-Tabs */}
              <div className="mx-1 h-4 w-px shrink-0 bg-subtle" />

              {/* Pinned Stock Tabs (Draggable + Closable + Dynamic) */}
              {preferences.pinned_symbol_tabs.map((sym) => {
                const isSymActive = activeDeskSymbol === sym;
                return (
                  <div
                    key={`pin-${sym}`}
                    draggable
                    onDragStart={(e) => {
                      setDragSym(sym);
                      e.dataTransfer.effectAllowed = "move";
                      e.dataTransfer.setData("text/plain", sym);
                    }}
                    onDragOver={(e) => {
                      e.preventDefault();
                      if (dragSym && dragSym !== sym) {
                        setOverSym(sym);
                      }
                    }}
                    onDragLeave={() => {
                      if (overSym === sym) setOverSym(null);
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      handleSymbolTabDrop(sym);
                    }}
                    onDragEnd={() => {
                      setDragSym(null);
                      setOverSym(null);
                    }}
                    className={cn(
                      "group flex shrink-0 cursor-grab items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] transition active:cursor-grabbing",
                      isSymActive
                        ? "border-emerald-300 bg-emerald-50 font-semibold text-emerald-700 dark:border-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                        : "border-subtle bg-surface text-ink-secondary hover:border-brand/40 hover:text-ink-primary",
                      overSym === sym && "ring-2 ring-emerald-400",
                      dragSym === sym && "opacity-45"
                    )}
                    title={`Drag to reorder · Open ${sym} on Paper Trade Desk`}
                  >
                    <GripVertical className="h-2.5 w-0 overflow-hidden opacity-0 transition-all group-hover:w-2.5 group-hover:opacity-70" />
                    <Link
                      href={`/desk?symbol=${encodeURIComponent(sym)}`}
                      draggable={false}
                      className="font-mono text-[11px]"
                    >
                      {sym}
                    </Link>
                    <button
                      type="button"
                      onClick={() => handleUnpinSymbol(sym)}
                      className="ml-0.5 rounded p-0.5 text-ink-muted hover:bg-elevated hover:text-rose-400"
                      title={`Close ${sym} tab`}
                    >
                      <X className="h-2.5 w-2.5" />
                    </button>
                  </div>
                );
              })}

              {/* Add Dynamic Stock Tab */}
              {pinInputOpen ? (
                <form onSubmit={handlePinSymbolSubmit} className="flex shrink-0 items-center gap-1">
                  <input
                    type="text"
                    value={pinSymbolText}
                    onChange={(e) => setPinSymbolText(e.target.value)}
                    placeholder="e.g. INFY"
                    autoFocus
                    className="input-terminal w-20 px-2 py-0.5 font-mono text-[11px] uppercase"
                  />
                  <button
                    type="submit"
                    className="rounded bg-brand px-2 py-0.5 text-[10px] font-semibold text-slate-950"
                  >
                    Pin
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setPinInputOpen(false);
                      setPinSymbolText("");
                    }}
                    className="rounded p-0.5 text-ink-muted hover:text-ink-primary"
                  >
                    <X className="h-3 w-3" />
                  </button>
                </form>
              ) : (
                <button
                  type="button"
                  onClick={() => setPinInputOpen(true)}
                  className="inline-flex shrink-0 items-center gap-1 rounded-md border border-dashed border-subtle px-2 py-1 text-[10px] font-medium text-ink-muted hover:border-brand/50 hover:text-brand"
                >
                  <Plus className="h-3 w-3" />
                  Pin Stock
                </button>
              )}
            </div>

            {/* Right Tab Customize Trigger + Sync Indicator */}
            <div className="flex shrink-0 items-center gap-2">
              {prefsSaving ? (
                <span className="hidden text-[10px] font-mono text-amber-400 sm:inline">
                  Saving...
                </span>
              ) : prefsSavedAt ? (
                <span className="hidden items-center gap-1 text-[10px] text-emerald-400 sm:inline-flex">
                  <Check className="h-3 w-3" />
                  Saved
                </span>
              ) : null}

              <button
                type="button"
                onClick={() => setCustomizeOpen((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-1 rounded border px-2 py-1 text-[10px] font-medium transition",
                  customizeOpen
                    ? "border-brand bg-brand/15 text-brand"
                    : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
                )}
                title="Customize workspace tabs, dock layout & density"
              >
                <SlidersHorizontal className="h-3 w-3" />
                <span className="hidden sm:inline">Tabs</span>
              </button>
            </div>

            {/* Customize Popover */}
            {customizeOpen && (
              <div className="panel absolute right-3 top-full z-50 mt-1 w-72 p-3 text-xs shadow-2xl">
                <div className="mb-2 flex items-center justify-between border-b border-subtle pb-2">
                  <span className="font-bold uppercase tracking-wider text-ink-secondary text-[10px]">
                    Per-User Workspace Layout
                  </span>
                  <button
                    type="button"
                    onClick={() => setCustomizeOpen(false)}
                    className="text-ink-muted hover:text-ink-primary"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>

                <div className="space-y-3">
                  <div>
                    <div className="mb-1 text-[10px] font-medium text-ink-muted">
                      Tab Dock Location
                    </div>
                    <div className="grid grid-cols-3 gap-1">
                      {(
                        [
                          ["top_tabs", "Top Bar"],
                          ["sidebar", "Sidebar"],
                          ["both", "Both"],
                        ] as Array<[NavLayout, string]>
                      ).map(([val, lbl]) => (
                        <button
                          key={val}
                          type="button"
                          onClick={() => void updatePreferences({ nav_layout: val })}
                          className={cn(
                            "rounded border py-1 text-[10px] font-medium",
                            preferences.nav_layout === val
                              ? "border-brand bg-brand/15 text-brand"
                              : "border-subtle bg-elevated text-ink-secondary"
                          )}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <div className="mb-1 text-[10px] font-medium text-ink-muted">
                      Show / Hide Tabs (Drag tabs to reorder)
                    </div>
                    <div className="space-y-1">
                      {orderedTabs.map((t) => {
                        const visible =
                          t.locked || !preferences.hidden_tabs.includes(t.id);
                        return (
                          <label
                            key={t.id}
                            className="flex items-center justify-between rounded bg-elevated/50 px-2 py-1 text-[11px]"
                          >
                            <span>{t.label}</span>
                            <input
                              type="checkbox"
                              checked={visible}
                              disabled={t.locked}
                              onChange={() => toggleTabVisibility(t.id)}
                              className="accent-sky-400"
                            />
                          </label>
                        );
                      })}
                    </div>
                  </div>

                  <div className="flex items-center justify-between border-t border-subtle pt-2">
                    <button
                      type="button"
                      onClick={() => void resetPreferences()}
                      className="inline-flex items-center gap-1 text-[11px] text-ink-secondary hover:text-brand"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Reset Tabs & Panels
                    </button>
                    <Link
                      href="/settings#preferences"
                      onClick={() => setCustomizeOpen(false)}
                      className="text-[11px] font-semibold text-brand hover:underline"
                    >
                      All Settings →
                    </Link>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Cold-Start / Engine Notice Strip */}
        {engineWaking && (
          <div className="flex items-center justify-center gap-2 border-t border-amber-500/30 bg-amber-500/10 px-3 py-1 text-[11px] text-amber-300">
            <span className="h-2 w-2 animate-ping rounded-full bg-amber-400" />
            Waking Quant Engine… cold starts may take up to 30 seconds.
          </div>
        )}
      </header>

      <div className="flex flex-1">
        {/* Left Navigation Rail (Draggable, Desktop) */}
        {showSidebar && (
          <aside className="no-print hidden w-52 shrink-0 flex-col justify-between border-r border-subtle bg-surface p-2.5 lg:flex">
            <div className="space-y-2">
              <div className="flex items-center justify-between px-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                <span>Workspace</span>
                <span className="font-normal opacity-75">Drag to sort</span>
              </div>
              <nav className="space-y-1">
                {visibleTabs.map((item) => {
                  const Icon = TAB_ICONS[item.id] ?? LayoutDashboard;
                  const active =
                    item.href === "/"
                      ? pathname === "/"
                      : pathname.startsWith(item.href);
                  return (
                    <div
                      key={item.id}
                      draggable
                      onDragStart={(e) => {
                        setDragTabId(item.id);
                        e.dataTransfer.effectAllowed = "move";
                        e.dataTransfer.setData("text/plain", item.id);
                      }}
                      onDragOver={(e) => {
                        e.preventDefault();
                        if (dragTabId && dragTabId !== item.id) {
                          setOverTabId(item.id);
                        }
                      }}
                      onDragLeave={() => {
                        if (overTabId === item.id) setOverTabId(null);
                      }}
                      onDrop={(e) => {
                        e.preventDefault();
                        handleTabDrop(item.id);
                      }}
                      onDragEnd={() => {
                        setDragTabId(null);
                        setOverTabId(null);
                      }}
                      className={cn(
                        "group flex items-center gap-1 rounded-md transition",
                        active
                          ? "bg-brand/15 text-brand ring-1 ring-brand/30"
                          : "text-ink-secondary hover:bg-elevated hover:text-ink-primary",
                        overTabId === item.id && "ring-2 ring-brand",
                        dragTabId === item.id && "opacity-45"
                      )}
                    >
                      <span
                        title="Drag to reorder"
                        className="cursor-grab pl-1.5 text-ink-muted opacity-30 group-hover:opacity-90 active:cursor-grabbing"
                      >
                        <GripVertical className="h-3.5 w-3.5" />
                      </span>
                      <Link
                        href={item.href}
                        draggable={false}
                        className="flex flex-1 items-center gap-2 py-2 pr-2.5 text-xs font-medium"
                      >
                        <Icon className="h-4 w-4 shrink-0" />
                        <span>{item.label}</span>
                      </Link>
                    </div>
                  );
                })}
              </nav>
            </div>

            <div className="space-y-2 border-t border-subtle pt-3 text-[11px] text-ink-muted">
              <div className="rounded-md border border-subtle bg-elevated/70 p-2">
                <div className="flex items-center gap-1.5 font-semibold text-ink-secondary">
                  <ShieldAlert className="h-3.5 w-3.5 text-amber-400" />
                  <span>Zero Fake Prices</span>
                </div>
                <p className="mt-1 leading-relaxed text-[10px]">
                  Every quote & candle carries live/delayed provenance.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setAuthModalOpen(true)}
                className="w-full rounded border border-subtle bg-elevated/60 px-2.5 py-1.5 text-left text-[10px] hover:border-brand/50"
              >
                <div className="truncate font-semibold text-ink-primary">
                  {accountLabel} ({accountHandle})
                </div>
                <div className="text-brand">
                  {authMode === "SUPABASE"
                    ? "Manage cloud account →"
                    : "Switch / Create account →"}
                </div>
              </button>
            </div>
          </aside>
        )}

        {/* Mobile Drawer Navigation */}
        {mobileNavOpen && (
          <div className="no-print fixed inset-0 top-12 z-40 bg-black/60 lg:hidden">
            <nav className="h-full w-64 space-y-1 border-r border-subtle bg-surface p-3">
              {visibleTabs.map((item) => {
                const Icon = TAB_ICONS[item.id] ?? LayoutDashboard;
                const active =
                  item.href === "/"
                    ? pathname === "/"
                    : pathname.startsWith(item.href);
                return (
                  <Link
                    key={item.id}
                    href={item.href}
                    onClick={() => setMobileNavOpen(false)}
                    className={cn(
                      "flex items-center gap-2.5 rounded-md px-3 py-2.5 text-xs font-medium",
                      active
                        ? "bg-brand/15 text-brand"
                        : "text-ink-secondary hover:bg-elevated"
                    )}
                  >
                    <Icon className="h-4 w-4" />
                    <span>{item.label}</span>
                  </Link>
                );
              })}
              <div className="space-y-2 border-t border-subtle pt-3">
                <button
                  type="button"
                  onClick={() => {
                    setMobileNavOpen(false);
                    setAuthModalOpen(true);
                  }}
                  className="flex w-full items-center justify-between rounded-md border border-subtle bg-elevated px-3 py-2 text-xs text-brand"
                >
                  <span>Accounts</span>
                  <span className="font-mono">{accountHandle}</span>
                </button>
                <button
                  type="button"
                  onClick={toggleExplainMode}
                  className="flex w-full items-center justify-between rounded-md border border-subtle bg-elevated px-3 py-2 text-xs text-ink-secondary"
                >
                  <span>Beginner Explain Mode</span>
                  <span className="font-semibold text-brand">
                    {explainMode ? "ON" : "OFF"}
                  </span>
                </button>
              </div>
            </nav>
          </div>
        )}

        {/* Main Workspace Canvas */}
        <main
          className={cn(
            "flex-1 overflow-x-hidden",
            isComfortable ? "p-4 sm:p-6 lg:p-7" : "p-3 sm:p-4 lg:p-5"
          )}
        >
          {children}
        </main>
      </div>

      {/* Footer with Mandatory Apache-2.0 TradingView Attribution */}
      <footer className="no-print border-t border-subtle bg-surface px-4 pb-20 pt-2.5 text-[11px] text-ink-muted lg:pb-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            Vijay TradeLab · Virtual Paper Trading & Quantitative Strategy Research
            only. Zero real-money routing or investment advice.
          </div>
          <div>
            Charts powered by{" "}
            <a
              href="https://www.tradingview.com/lightweight-charts/"
              target="_blank"
              rel="noreferrer"
              className="text-brand hover:underline"
            >
              TradingView Lightweight Charts™
            </a>{" "}
            (Apache-2.0) ·{" "}
            <Link href="/settings#licenses" className="hover:underline">
              Open Source Licenses
            </Link>
          </div>
        </div>
      </footer>

      {/* Mobile Bottom Navigation Bar */}
      <nav
        aria-label="Mobile quick navigation"
        className="no-print fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-subtle bg-surface/95 backdrop-blur lg:hidden"
      >
        {[
          { href: "/", label: "Home", icon: LayoutDashboard, activeMatch: (p: string) => p === "/" },
          { href: "/holdings", label: "Holdings", icon: Layers, activeMatch: (p: string) => p.startsWith("/holdings") },
          { href: "/chart", label: "Chart", icon: LineChart, activeMatch: (p: string) => p.startsWith("/chart") },
          { href: "/desk", label: "Trade", icon: CandlestickChart, activeMatch: (p: string) => p.startsWith("/desk") },
        ].map((item) => {
          const Icon = item.icon;
          const isActive = item.activeMatch(pathname);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-medium transition",
                isActive ? "text-brand" : "text-ink-muted hover:text-ink-primary"
              )}
            >
              <Icon className="h-4 w-4" />
              <span>{item.label}</span>
            </Link>
          );
        })}
        <button
          type="button"
          onClick={() => setMobileNavOpen((v) => !v)}
          className={cn(
            "flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-medium transition",
            mobileNavOpen ? "text-brand" : "text-ink-muted hover:text-ink-primary"
          )}
        >
          <Menu className="h-4 w-4" />
          <span>More</span>
        </button>
      </nav>

      <PortfolioCreateModal
        open={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
      />
      <AuthModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
      />
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <React.Suspense
      fallback={
        <div className="min-h-screen bg-canvas text-ink-primary p-4 text-xs">
          Loading Vijay TradeLab workspace...
        </div>
      }
    >
      <AppShellInner>{children}</AppShellInner>
    </React.Suspense>
  );
}
