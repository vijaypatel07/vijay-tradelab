"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  CheckCircle2,
  Database,
  Download,
  GripVertical,
  Layout,
  LogIn,
  LogOut,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Scale,
  Server,
  Shield,
  Sliders,
  UserPlus,
  Users,
  X,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { HelpTip } from "@/components/HelpTip";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTimeIST, toNum } from "@/lib/format";
import { getSupabaseClient } from "@/lib/supabase";
import {
  moveItemByOffset,
  reorderItems,
  TAB_DEFINITIONS,
} from "@/lib/workspacePrefs";
import type {
  ChargeProfile,
  ChartTimeframe,
  CompactDensity,
  NavLayout,
  OrderType,
  PreferredMarket,
  ProviderHealthItem,
} from "@/types/api";

const DESK_PANEL_LABELS: Record<string, string> = {
  chart: "Stock Telemetry & Chart",
  order_ticket: "Order Ticket",
};

const OVERVIEW_PANEL_LABELS: Record<string, string> = {
  kpis: "Portfolio Summary",
  positions: "Active Holdings",
  orders: "Orders",
};

export default function SettingsPage() {
  const {
    activePortfolio,
    activePortfolioId,
    refreshPortfolios,
    health,
    refreshHealth,
    authMode,
    accountSessionKind,
    userEmail,
    profile,
    preferences,
    prefsSaving,
    prefsSavedAt,
    updatePreferences,
    resetPreferences,
    devUserId,
    updateDevUserId,
    localAccounts,
    setAuthModalOpen,
    signOut,
  } = useWorkspace();

  const [providers, setProviders] = useState<ProviderHealthItem[]>([]);
  const [loadingProviders, setLoadingProviders] = useState(false);
  const [providerError, setProviderError] = useState<unknown>(null);
  const [guideTab, setGuideTab] = useState<"ANGEL" | "UPSTOX" | "TWELVEDATA">(
    "ANGEL"
  );

  // Supabase Auth state
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authMessage, setAuthMessage] = useState<string | null>(null);
  const [authErr, setAuthErr] = useState<string | null>(null);

  // Local Sandbox Dev ID fallback editor
  const [devIdInput, setDevIdInput] = useState(devUserId);

  // Per-user profile & settings draft
  const [displayNameDraft, setDisplayNameDraft] = useState(
    profile?.display_name ?? "Trader"
  );
  const [slippageDraft, setSlippageDraft] = useState(
    String(toNum(preferences.default_slippage_bps, 5))
  );
  const [newPinSymbol, setNewPinSymbol] = useState("");
  const [dragTabId, setDragTabId] = useState<string | null>(null);
  const [saveConfirmMsg, setSaveConfirmMsg] = useState<string | null>(null);
  const [exportingData, setExportingData] = useState(false);
  const [resetConfirmText, setResetConfirmText] = useState("");
  const [resetCapitalInput, setResetCapitalInput] = useState("");
  const [resetBusy, setResetBusy] = useState(false);
  const [resetResultMsg, setResetResultMsg] = useState<string | null>(null);
  const [resetErr, setResetErr] = useState<unknown>(null);

  useEffect(() => {
    setDevIdInput(devUserId);
  }, [devUserId]);

  useEffect(() => {
    if (profile?.display_name) {
      setDisplayNameDraft(profile.display_name);
    }
  }, [profile?.display_name]);

  useEffect(() => {
    setSlippageDraft(String(toNum(preferences.default_slippage_bps, 5)));
  }, [preferences.default_slippage_bps]);

  const loadProviders = useCallback(async () => {
    setLoadingProviders(true);
    setProviderError(null);
    try {
      const list = await quantApi.getProviderStatus();
      setProviders(list);
    } catch (err) {
      setProviderError(err);
    } finally {
      setLoadingProviders(false);
    }
  }, []);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  async function handleSupabaseAuth(mode: "SIGNIN" | "SIGNUP") {
    const sb = getSupabaseClient();
    if (!sb) return;
    setAuthBusy(true);
    setAuthErr(null);
    setAuthMessage(null);
    try {
      if (mode === "SIGNIN") {
        const { error } = await sb.auth.signInWithPassword({ email, password });
        if (error) throw error;
        setAuthMessage("Signed in successfully.");
      } else {
        const { error } = await sb.auth.signUp({ email, password });
        if (error) throw error;
        setAuthMessage("Check your inbox to confirm your Supabase account.");
      }
    } catch (err) {
      setAuthErr(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  async function handleSaveAccountSettings(e: React.FormEvent) {
    e.preventDefault();
    const slipVal = Math.max(0, Math.min(200, Number(slippageDraft) || 0));
    await updatePreferences(
      { default_slippage_bps: slipVal },
      { displayName: displayNameDraft.trim() || "Trader" }
    );
    setSaveConfirmMsg("Profile & workspace preferences saved to your account.");
    setTimeout(() => setSaveConfirmMsg(null), 3500);
  }

  function handleToggleTabVisibility(tabId: string) {
    if (tabId === "settings") return;
    const isHidden = preferences.hidden_tabs.includes(tabId);
    const nextHidden = isHidden
      ? preferences.hidden_tabs.filter((t) => t !== tabId)
      : [...preferences.hidden_tabs, tabId];
    void updatePreferences({ hidden_tabs: nextHidden });
  }

  function handleAddPinnedSymbol(e: React.FormEvent) {
    e.preventDefault();
    const sym = newPinSymbol.trim().toUpperCase().replace(/[^A-Z0-9&.-]/g, "");
    if (!sym) return;
    if (!preferences.pinned_symbol_tabs.includes(sym)) {
      void updatePreferences({
        pinned_symbol_tabs: [...preferences.pinned_symbol_tabs, sym].slice(0, 10),
      });
    }
    setNewPinSymbol("");
  }

  async function handleExportJson() {
    setExportingData(true);
    try {
      const data = await quantApi.exportAccountData();
      const blob = new Blob([JSON.stringify(data, null, 2)], {
        type: "application/json;charset=utf-8",
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.setAttribute(
        "download",
        `vijay_tradelab_backup_${new Date().toISOString().slice(0, 10)}.json`
      );
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } finally {
      setExportingData(false);
    }
  }

  async function handleResetPortfolio(e: React.FormEvent) {
    e.preventDefault();
    if (!activePortfolioId) return;
    setResetErr(null);
    setResetResultMsg(null);
    setResetBusy(true);
    try {
      const capNum = Number(resetCapitalInput);
      const res = await quantApi.resetPortfolio(activePortfolioId, {
        confirm_text: resetConfirmText.trim(),
        new_initial_capital:
          resetCapitalInput.trim() && Number.isFinite(capNum) && capNum > 0
            ? capNum
            : null,
        clear_open_positions: true,
      });
      setResetConfirmText("");
      setResetCapitalInput("");
      setResetResultMsg(res.message);
      await refreshPortfolios();
    } catch (err) {
      setResetErr(err);
    } finally {
      setResetBusy(false);
    }
  }

  const tabMetaById = new Map(TAB_DEFINITIONS.map((t) => [t.id, t]));

  return (
    <div className="mx-auto max-w-5xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-base font-bold text-ink-primary">
            Accounts, Per-User Workspace Settings & Data Feeds
          </h1>
          <p className="text-[11px] text-ink-muted">
            Create dedicated trader accounts, customize draggable tabs & desk layout
            saved on your account, and manage ₹0 broker feeds
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            void refreshHealth();
            void loadProviders();
          }}
          className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs hover:border-brand/50"
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", loadingProviders && "animate-spin")}
          />
          Refresh Health
        </button>
      </div>

      {/* Dedicated Multi-User Account Hub */}
      <div className="panel p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle pb-3">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-brand" />
            <div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                Trader Account & Multi-User Isolation
              </h2>
              <p className="text-[11px] text-ink-muted">
                Every user account owns dedicated portfolios, order history, trade
                journals, backtests & UI layout preferences
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span
              className={cn(
                "rounded border px-2 py-0.5 font-mono text-[10px] font-semibold",
                accountSessionKind === "SUPABASE"
                  ? "border-emerald-500/40 bg-emerald-500/10 text-bull"
                  : accountSessionKind === "LOCAL_ACCOUNT"
                    ? "border-brand/40 bg-brand/10 text-brand"
                    : "border-sky-500/40 bg-sky-500/10 text-sky-700 dark:text-sky-400"
              )}
            >
              {accountSessionKind}
            </span>
            <HelpTip topic="settings_session_mode" />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-subtle bg-elevated/50 p-3 text-xs">
          <div>
            <div className="flex items-center gap-2 font-semibold text-ink-primary">
              <CheckCircle2 className="h-4 w-4 text-bull" />
              <span>{profile?.display_name ?? "Trader"}</span>
              {profile?.username && (
                <span className="rounded bg-brand/15 px-1.5 py-0.5 font-mono text-[10px] text-brand">
                  @{profile.username}
                </span>
              )}
            </div>
            <div className="mt-1 font-mono text-[10px] text-ink-muted">
              Account ID: {profile?.user_id ?? devUserId}
              {userEmail ? ` · ${userEmail}` : ""}
              {profile?.created_at
                ? ` · Created ${formatDateTimeIST(profile.created_at, { dateOnly: true })}`
                : ""}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void handleExportJson()}
              disabled={exportingData}
              className="inline-flex items-center gap-1.5 rounded border border-subtle bg-canvas px-3 py-1.5 text-xs font-medium text-ink-primary hover:border-brand/50"
            >
              <Download className="h-3.5 w-3.5 text-brand" />
              {exportingData ? "Exporting..." : "Export Full Backup (JSON)"}
            </button>
            <HelpTip topic="settings_export_backup" />
            <button
              type="button"
              onClick={() => setAuthModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded bg-brand px-3 py-1.5 text-xs font-semibold text-slate-950 hover:opacity-90"
            >
              <UserPlus className="h-3.5 w-3.5" />
              Create New Account / Switch User
            </button>
            {accountSessionKind !== "LOCAL_SANDBOX" && (
              <button
                type="button"
                onClick={() => void signOut()}
                className="inline-flex items-center gap-1.5 rounded border border-subtle bg-canvas px-3 py-1.5 text-xs text-ink-secondary hover:border-rose-500/50 hover:text-bear"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign Out
              </button>
            )}
          </div>
        </div>

        {authMode === "LOCAL_SANDBOX" ? (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <div className="rounded-lg border border-subtle bg-elevated/30 p-3 text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-ink-primary">
                  Registered Local Accounts ({localAccounts.length})
                </span>
                <button
                  type="button"
                  onClick={() => setAuthModalOpen(true)}
                  className="inline-flex items-center gap-1 text-[11px] text-brand hover:underline"
                >
                  <LogIn className="h-3 w-3" />
                  Sign In / Add User
                </button>
              </div>
              {localAccounts.length === 0 ? (
                <p className="text-[11px] text-ink-muted">
                  No dedicated local accounts created yet. Click{" "}
                  <strong>Create New Account</strong> above so multiple users can each
                  keep their own portfolios, journals, and saved workspace settings.
                </p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {localAccounts.map((acc) => (
                    <button
                      key={acc.user_id}
                      type="button"
                      onClick={() => setAuthModalOpen(true)}
                      className={cn(
                        "rounded border px-2 py-1 text-[11px] transition",
                        profile?.user_id === acc.user_id
                          ? "border-emerald-500/50 bg-emerald-500/10 text-bull font-semibold"
                          : "border-subtle bg-canvas text-ink-secondary hover:border-brand/40"
                      )}
                      title={`Joined ${formatDateTimeIST(acc.created_at, { dateOnly: true })}`}
                    >
                      {acc.display_name}{" "}
                      <span className="font-mono text-[10px] opacity-75">
                        @{acc.username}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-lg border border-subtle bg-elevated/30 p-3 text-xs space-y-2">
              <div className="font-semibold text-ink-primary">
                Quick Dev Sandbox Header (Advanced)
              </div>
              <p className="text-[11px] text-ink-muted">
                Used only when not signed into a dedicated password account or
                Supabase session.
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="text"
                  aria-label="Developer sandbox user ID"
                  value={devIdInput}
                  onChange={(e) => setDevIdInput(e.target.value)}
                  className="input-terminal font-mono flex-1 min-w-[180px] px-2.5 py-1.5"
                  placeholder="Dev User UUID"
                />
                <button
                  type="button"
                  onClick={() => updateDevUserId(devIdInput)}
                  className="rounded border border-subtle bg-elevated px-3 py-1.5 font-medium hover:border-brand/50"
                >
                  Use Sandbox ID
                </button>
              </div>
            </div>
          </div>
        ) : !userEmail ? (
          <div className="max-w-md space-y-3 text-xs">
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <input
                type="email"
                aria-label="Email address"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="Email address"
                className="input-terminal px-3 py-2"
              />
              <input
                type="password"
                aria-label="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Password"
                className="input-terminal px-3 py-2"
              />
            </div>
            {authErr && <div className="text-[11px] text-bear">{authErr}</div>}
            {authMessage && (
              <div className="text-[11px] text-bull">{authMessage}</div>
            )}
            <div className="flex gap-2">
              <button
                type="button"
                disabled={authBusy}
                onClick={() => void handleSupabaseAuth("SIGNIN")}
                className="rounded bg-brand px-4 py-1.5 font-semibold text-slate-950 disabled:opacity-50"
              >
                Sign In
              </button>
              <button
                type="button"
                disabled={authBusy}
                onClick={() => void handleSupabaseAuth("SIGNUP")}
                className="rounded border border-subtle bg-elevated px-4 py-1.5 font-medium text-ink-primary"
              >
                Create Account
              </button>
            </div>
          </div>
        ) : null}
      </div>

      {/* Per-User Workspace & Tab Customization (Persisted on Account) */}
      <div id="preferences" className="panel p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle pb-3">
          <div className="flex items-center gap-2">
            <Sliders className="h-4 w-4 text-brand" />
            <div>
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                Per-User Workspace, Draggable Tabs & Trading Defaults
              </h2>
              <p className="text-[11px] text-ink-muted">
                Every setting below saves directly to your account profile in the
                database
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 text-[11px]">
            {prefsSaving ? (
              <span className="font-mono text-warn">Syncing...</span>
            ) : prefsSavedAt ? (
              <span className="inline-flex items-center gap-1 text-bull">
                <Check className="h-3.5 w-3.5" />
                Saved to account
              </span>
            ) : null}
            <button
              type="button"
              onClick={() => void resetPreferences()}
              className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 text-[11px] text-ink-secondary hover:text-brand"
            >
              <RotateCcw className="h-3 w-3" />
              Reset Defaults
            </button>
            <HelpTip topic="settings_reset_defaults" />
          </div>
        </div>

        <form onSubmit={handleSaveAccountSettings} className="space-y-4 text-xs">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <label className="mb-1 block text-ink-secondary">Display Name</label>
              <input
                type="text"
                aria-label="Display name"
                value={displayNameDraft}
                onChange={(e) => setDisplayNameDraft(e.target.value)}
                className="input-terminal w-full px-2.5 py-1.5"
                required
              />
            </div>

            <div>
              <label className="mb-1 block text-ink-secondary">
                Tab Dock Placement
              </label>
              <select
                aria-label="Tab dock placement"
                value={preferences.nav_layout}
                onChange={(e) =>
                  void updatePreferences({ nav_layout: e.target.value as NavLayout })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="both">Both (Top Tabs + Left Sidebar)</option>
                <option value="top_tabs">Top Horizontal Tabs Only</option>
                <option value="sidebar">Left Sidebar Only</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-ink-secondary">UI Density</label>
              <select
                aria-label="User interface density"
                value={preferences.compact_density}
                onChange={(e) =>
                  void updatePreferences({
                    compact_density: e.target.value as CompactDensity,
                  })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="compact">Compact Terminal</option>
                <option value="comfortable">Comfortable Spacing</option>
              </select>
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Theme & Tooltips</label>
                <HelpTip topic="settings_explain_mode" />
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    void updatePreferences({
                      theme: preferences.theme === "dark" ? "light" : "dark",
                    })
                  }
                  className="rounded border border-subtle bg-elevated py-1.5 font-medium hover:border-brand/50"
                >
                  Theme: {preferences.theme.toUpperCase()}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    void updatePreferences({
                      beginner_explain_mode: !preferences.beginner_explain_mode,
                    })
                  }
                  className="rounded border border-subtle bg-elevated py-1.5 font-medium hover:border-brand/50"
                >
                  Explain: {preferences.beginner_explain_mode ? "ON" : "OFF"}
                </button>
              </div>
            </div>
          </div>

          {/* Default Trading & Market Settings */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Preferred Market</label>
                <HelpTip topic="settings_preferred_market" />
              </div>
              <select
                aria-label="Preferred market"
                value={preferences.preferred_market}
                onChange={(e) =>
                  void updatePreferences({
                    preferred_market: e.target.value as PreferredMarket,
                  })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="NSE">NSE</option>
                <option value="BSE">BSE</option>
                <option value="BOTH">NSE + BSE</option>
              </select>
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Default Segment</label>
                <HelpTip topic="settings_default_segment" />
              </div>
              <select
                aria-label="Default segment"
                value={preferences.default_charge_profile}
                onChange={(e) =>
                  void updatePreferences({
                    default_charge_profile: e.target.value as ChargeProfile,
                  })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="NSE_CNC">Equity Delivery (CNC)</option>
                <option value="NSE_MIS">Intraday (MIS)</option>
                <option value="RAW">Raw Zero-Fee</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-ink-secondary">
                Default Chart Timeframe
              </label>
              <select
                aria-label="Default chart timeframe"
                value={preferences.default_timeframe}
                onChange={(e) =>
                  void updatePreferences({
                    default_timeframe: e.target.value as ChartTimeframe,
                  })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="5m">5m Intraday</option>
                <option value="15m">15m Intraday</option>
                <option value="1h">1h Swing</option>
                <option value="1d">1d Daily</option>
                <option value="1wk">1wk Weekly</option>
                <option value="1mo">1mo Monthly</option>
              </select>
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Default Slippage (bps)</label>
                <HelpTip topic="settings_default_slippage" />
              </div>
              <div className="flex gap-1.5">
                <input
                  type="number"
                  aria-label="Default slippage basis points"
                  min={0}
                  max={200}
                  step="0.5"
                  value={slippageDraft}
                  onChange={(e) => setSlippageDraft(e.target.value)}
                  className="input-terminal num-mono flex-1 px-2.5 py-1.5"
                />
                <span className="inline-flex items-center gap-1">
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded bg-brand px-3 py-1.5 font-semibold text-slate-950 hover:opacity-90"
                  >
                    <Save className="h-3.5 w-3.5" />
                    Save
                  </button>
                  <HelpTip topic="settings_save_profile" />
                </span>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3 pt-1">
            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Default Order Type</label>
                <HelpTip topic="settings_default_order_type" />
              </div>
              <select
                aria-label="Default order type"
                value={preferences.default_order_type || "MARKET"}
                onChange={(e) =>
                  void updatePreferences({
                    default_order_type: e.target.value as OrderType,
                  })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="MARKET">MARKET</option>
                <option value="LIMIT">LIMIT</option>
                <option value="STOP">STOP (SL-M)</option>
                <option value="STOP_LIMIT">STOP LIMIT</option>
              </select>
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Terminal Auto-Refresh</label>
                <HelpTip topic="settings_auto_refresh" />
              </div>
              <select
                aria-label="Terminal auto-refresh interval"
                value={String(preferences.data_refresh_seconds ?? 30)}
                onChange={(e) =>
                  void updatePreferences({
                    data_refresh_seconds: Number(e.target.value),
                  })
                }
                className="input-terminal w-full px-2.5 py-1.5"
              >
                <option value="0">Manual Only</option>
                <option value="15">Every 15 seconds</option>
                <option value="30">Every 30 seconds</option>
                <option value="60">Every 60 seconds</option>
              </select>
            </div>

            <div className="flex items-end gap-1">
              <button
                type="button"
                onClick={() =>
                  void updatePreferences({
                    notifications_enabled: !(preferences.notifications_enabled ?? true),
                  })
                }
                className={cn(
                  "w-full rounded border px-3 py-1.5 text-xs font-medium",
                  (preferences.notifications_enabled ?? true)
                    ? "border-emerald-500/50 bg-emerald-500/15 text-bull"
                    : "border-subtle bg-elevated text-ink-muted"
                )}
              >
                Alerts &amp; Telemetry: {(preferences.notifications_enabled ?? true) ? "ON" : "OFF"}
              </button>
              <HelpTip topic="settings_alerts_telemetry" />
            </div>
          </div>

          {saveConfirmMsg && (
            <div className="rounded border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-[11px] text-bull">
              {saveConfirmMsg}
            </div>
          )}
        </form>

        {/* Draggable Tabs Order + Desk/Overview Panel Arrangement */}
        <div className="grid grid-cols-1 gap-4 pt-2 md:grid-cols-2">
          <div className="rounded-lg border border-subtle bg-elevated/35 p-3 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 font-semibold text-ink-primary">
                <Layout className="h-3.5 w-3.5 text-brand" />
                Dynamic Module Tab Order (Drag or Arrow Move)
              </span>
            </div>
            <div className="space-y-1.5">
              {preferences.tab_order.map((tabId, idx) => {
                const def = tabMetaById.get(tabId);
                if (!def) return null;
                const isVisible =
                  def.locked || !preferences.hidden_tabs.includes(tabId);
                return (
                  <div
                    key={tabId}
                    draggable
                    onDragStart={() => setDragTabId(tabId)}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => {
                      e.preventDefault();
                      if (dragTabId && dragTabId !== tabId) {
                        void updatePreferences({
                          tab_order: reorderItems(
                            preferences.tab_order,
                            dragTabId,
                            tabId
                          ),
                        });
                      }
                      setDragTabId(null);
                    }}
                    onDragEnd={() => setDragTabId(null)}
                    className="flex items-center justify-between rounded border border-subtle bg-canvas px-2.5 py-1.5"
                  >
                    <div className="flex items-center gap-2">
                      <span
                        title="Drag to reorder"
                        className="cursor-grab text-ink-muted hover:text-brand"
                      >
                        <GripVertical className="h-3.5 w-3.5" />
                      </span>
                      <span className="font-medium text-ink-primary">
                        {def.label}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <label className="flex items-center gap-1 text-[10px] text-ink-muted">
                        <input
                          type="checkbox"
                          checked={isVisible}
                          disabled={def.locked}
                          onChange={() => handleToggleTabVisibility(tabId)}
                          className="accent-sky-400"
                        />
                        Show
                      </label>
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() =>
                          void updatePreferences({
                            tab_order: moveItemByOffset(
                              preferences.tab_order,
                              tabId,
                              -1
                            ),
                          })
                        }
                        className="rounded p-0.5 text-ink-muted hover:bg-elevated disabled:opacity-30"
                        title="Move up"
                      >
                        <ArrowUp className="h-3 w-3" />
                      </button>
                      <button
                        type="button"
                        disabled={idx === preferences.tab_order.length - 1}
                        onClick={() =>
                          void updatePreferences({
                            tab_order: moveItemByOffset(
                              preferences.tab_order,
                              tabId,
                              1
                            ),
                          })
                        }
                        className="rounded p-0.5 text-ink-muted hover:bg-elevated disabled:opacity-30"
                        title="Move down"
                      >
                        <ArrowDown className="h-3 w-3" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="space-y-3">
            {/* Pinned Stock Tabs */}
            <div className="rounded-lg border border-subtle bg-elevated/35 p-3 space-y-2 text-xs">
              <div className="font-semibold text-ink-primary">
                <span className="inline-flex items-center gap-1">
                  Pinned Quick-Stock Desk Tabs
                  <HelpTip topic="settings_pinned_tabs" />
                </span>
              </div>
              <form onSubmit={handleAddPinnedSymbol} className="flex gap-1.5">
                <input
                  type="text"
                  value={newPinSymbol}
                  onChange={(e) => setNewPinSymbol(e.target.value)}
                  placeholder="Pin NSE ticker (e.g. SBIN, INFY)..."
                  className="input-terminal flex-1 px-2.5 py-1 font-mono uppercase"
                />
                <button
                  type="submit"
                  className="inline-flex items-center gap-1 rounded bg-brand px-2.5 py-1 font-semibold text-slate-950"
                >
                  <Plus className="h-3.5 w-3.5" />
                  Pin
                </button>
              </form>
              <div className="flex flex-wrap gap-1.5">
                {preferences.pinned_symbol_tabs.map((sym) => (
                  <span
                    key={sym}
                    className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-2 py-0.5 font-mono text-[11px]"
                  >
                    {sym}
                    <button
                      type="button"
                      onClick={() =>
                        void updatePreferences({
                          pinned_symbol_tabs:
                            preferences.pinned_symbol_tabs.filter((s) => s !== sym),
                        })
                      }
                      className="text-ink-muted hover:text-bear"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            </div>

            {/* Draggable Desk & Overview Pane Order */}
            <div className="rounded-lg border border-subtle bg-elevated/35 p-3 space-y-2.5 text-xs">
              <div>
                <div className="mb-1 flex items-center justify-between">
                  <span className="font-semibold text-ink-primary">
                    Trade Desk Column Order
                  </span>
                  <div className="flex gap-1 text-[10px]">
                    <button
                      type="button"
                      onClick={() =>
                        void updatePreferences({
                          desk_panel_order: ["order_ticket", "chart"],
                        })
                      }
                      className="rounded border border-subtle bg-canvas px-1.5 py-0.5 hover:border-brand/50"
                    >
                      Ticket Left
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void updatePreferences({
                          desk_panel_order: ["chart", "order_ticket"],
                        })
                      }
                      className="rounded border border-subtle bg-canvas px-1.5 py-0.5 hover:border-brand/50"
                    >
                      Classic 3-Pane
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {preferences.desk_panel_order.map((pid, idx) => (
                    <div
                      key={pid}
                      className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-2 py-1 text-[11px]"
                    >
                      <span>{DESK_PANEL_LABELS[pid] ?? pid}</span>
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() =>
                          void updatePreferences({
                            desk_panel_order: moveItemByOffset(
                              preferences.desk_panel_order,
                              pid,
                              -1
                            ),
                          })
                        }
                        className="text-ink-muted hover:text-brand disabled:opacity-30"
                      >
                        ←
                      </button>
                      <button
                        type="button"
                        disabled={idx === preferences.desk_panel_order.length - 1}
                        onClick={() =>
                          void updatePreferences({
                            desk_panel_order: moveItemByOffset(
                              preferences.desk_panel_order,
                              pid,
                              1
                            ),
                          })
                        }
                        className="text-ink-muted hover:text-brand disabled:opacity-30"
                      >
                        →
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1 font-semibold text-ink-primary">
                  Overview Command Center Section Order
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {preferences.overview_panel_order.map((oid, idx) => (
                    <div
                      key={oid}
                      className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-2 py-1 text-[11px]"
                    >
                      <span>{OVERVIEW_PANEL_LABELS[oid] ?? oid}</span>
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() =>
                          void updatePreferences({
                            overview_panel_order: moveItemByOffset(
                              preferences.overview_panel_order,
                              oid,
                              -1
                            ),
                          })
                        }
                        className="text-ink-muted hover:text-brand disabled:opacity-30"
                      >
                        ←
                      </button>
                      <button
                        type="button"
                        disabled={idx === preferences.overview_panel_order.length - 1}
                        onClick={() =>
                          void updatePreferences({
                            overview_panel_order: moveItemByOffset(
                              preferences.overview_panel_order,
                              oid,
                              1
                            ),
                          })
                        }
                        className="text-ink-muted hover:text-brand disabled:opacity-30"
                      >
                        →
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Quant Engine Status Card */}
      <div className="panel p-4">
        <div className="mb-3 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-ink-secondary">
          <Server className="h-4 w-4 text-brand" />
          <span className="inline-flex items-center gap-1">
            Quant Engine Runtime Status
            <HelpTip topic="settings_engine_runtime" />
          </span>
        </div>
        <div className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-4">
          <div className="rounded border border-subtle bg-elevated/50 p-3">
            <div className="text-[10px] text-ink-muted">Status</div>
            <div className="mt-0.5 font-mono font-bold text-bull">
              {health?.status ?? "UNREACHABLE"}
            </div>
          </div>
          <div className="rounded border border-subtle bg-elevated/50 p-3">
            <div className="text-[10px] text-ink-muted">Database Mode</div>
            <div className="mt-0.5 flex items-center gap-1.5 font-mono font-bold">
              <Database className="h-3.5 w-3.5 text-brand" />
              {health?.db_mode ?? "—"}
            </div>
          </div>
          <div className="rounded border border-subtle bg-elevated/50 p-3">
            <div className="text-[10px] text-ink-muted">Auth Mode</div>
            <div className="mt-0.5 font-mono font-bold">
              {health?.auth_mode ?? authMode}
            </div>
          </div>
          <div className="rounded border border-subtle bg-elevated/50 p-3">
            <div className="text-[10px] text-ink-muted">Active Quote Feed</div>
            <div className="mt-0.5 font-mono font-bold text-brand">
              {health?.active_quote_provider ?? "—"}
            </div>
          </div>
        </div>
      </div>

      {/* Market Data Provider Health Cards */}
      <div className="panel p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="inline-flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
            Market Data Feed Priority
            <HelpTip topic="settings_feed_priority" />
          </h2>
          <span className="inline-flex items-center gap-1 text-[10px] text-ink-muted">
            Priority: Live Broker → Twelve Data → NSE public feed (daily)
            <HelpTip topic="settings_freshness_tiers" />
          </span>
        </div>

        <ErrorBanner error={providerError} onRetry={loadProviders} />

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {providers.map((p) => (
            <div
              key={p.provider_id}
              className="rounded-lg border border-subtle bg-elevated/40 p-3.5 text-xs space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-ink-primary">{p.label}</span>
                  <FreshnessBadge tier={p.tier} compact />
                </div>
                <span
                  className={cn(
                    "rounded border px-2 py-0.5 font-mono text-[10px] font-semibold",
                    p.configured
                      ? "border-emerald-500/40 bg-emerald-500/10 text-bull"
                      : "border-subtle bg-canvas text-ink-muted"
                  )}
                >
                  {p.configured ? "CONFIGURED" : "NOT CONFIGURED"}
                </span>
              </div>
              <p className="text-[11px] leading-relaxed text-ink-secondary">
                {p.notes}
              </p>
              <div className="flex items-center justify-between text-[10px] font-mono text-ink-muted">
                <span>ID: {p.provider_id}</span>
                <span className="text-brand">{p.cost_label}</span>
              </div>
            </div>
          ))}
        </div>

        {/* Step-by-Step ₹0 Broker Feed Guide */}
        <div className="mt-3 rounded-lg border border-subtle bg-canvas p-3.5 text-xs space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-semibold text-ink-primary">
              <Shield className="h-4 w-4 text-bull" />
              ₹0 Personal Broker Live Feed Setup (Server-Side Only)
            </div>
            <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[10px]">
              {(
                [
                  ["ANGEL", "Angel One SmartAPI"],
                  ["UPSTOX", "Upstox v2"],
                  ["TWELVEDATA", "Twelve Data"],
                ] as const
              ).map(([key, lbl]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setGuideTab(key)}
                  className={cn(
                    "rounded px-2.5 py-1 font-medium",
                    guideTab === key
                      ? "bg-brand text-slate-950"
                      : "text-ink-secondary"
                  )}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {guideTab === "ANGEL" && (
            <ol className="list-decimal space-y-1 pl-5 text-[11px] leading-relaxed text-ink-secondary">
              <li>
                Create a free SmartAPI app at{" "}
                <span className="font-mono text-brand">smartapi.angelbroking.com</span>{" "}
                using your personal Angel One demat account (₹0 API fee).
              </li>
              <li>
                Enable TOTP in SmartAPI security settings and copy your TOTP secret
                key.
              </li>
              <li>
                Add{" "}
                <span className="font-mono text-ink-primary">
                  ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, ANGEL_TOTP_SECRET
                </span>{" "}
                to your backend <span className="font-mono">.env</span> (never in{" "}
                <span className="font-mono">NEXT_PUBLIC_*</span>).
              </li>
              <li>
                Restart FastAPI and click Refresh Health above—quotes automatically
                upgrade to <span className="text-bull font-semibold">LIVE</span>.
              </li>
            </ol>
          )}

          {guideTab === "UPSTOX" && (
            <ol className="list-decimal space-y-1 pl-5 text-[11px] leading-relaxed text-ink-secondary">
              <li>
                Register a personal developer app on{" "}
                <span className="font-mono text-brand">upstox.com/developer</span>{" "}
                (₹0 API fee).
              </li>
              <li>
                Generate your daily OAuth access token and set{" "}
                <span className="font-mono text-ink-primary">
                  UPSTOX_ACCESS_TOKEN=...
                </span>{" "}
                in your FastAPI environment.
              </li>
              <li>
                Upstox v2 feeds NSE live LTP/OHLC directly. Without a broker or
                Twelve Data key, the free NSE public feed supplies delayed quotes
                and daily candles only.
              </li>
            </ol>
          )}

          {guideTab === "TWELVEDATA" && (
            <ol className="list-decimal space-y-1 pl-5 text-[11px] leading-relaxed text-ink-secondary">
              <li>
                Claim a free tier key (800 req/day, 8 req/min) at{" "}
                <span className="font-mono text-brand">twelvedata.com</span>.
              </li>
              <li>
                Set{" "}
                <span className="font-mono text-ink-primary">
                  TWELVEDATA_API_KEY=...
                </span>{" "}
                in FastAPI <span className="font-mono">.env</span> for secondary delayed
                quotes when broker live feeds are inactive.
              </li>
            </ol>
          )}
        </div>
      </div>

      {/* Safe Confirmed Virtual Portfolio Reset (Preserves History & Journal) */}
      {activePortfolio && (
        <div className="panel border-amber-500/30 p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-bold uppercase tracking-wider text-warn">
                <span className="inline-flex flex-wrap items-center gap-1">
                  Reset Virtual Portfolio Capital ({activePortfolio.name})
                  <HelpTip topic="settings_reset_portfolio" />
                </span>
              </h2>
              <p className="text-[11px] text-ink-muted">
                Restores virtual cash balance and clears open positions while keeping 100% of
                your permanent Trade History and Journal reflections intact.
              </p>
            </div>
          </div>

          <ErrorBanner error={resetErr} />

          {resetResultMsg && (
            <div className="rounded border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-bull">
              {resetResultMsg}
            </div>
          )}

          <form onSubmit={handleResetPortfolio} className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              type="number"
              min="1000"
              step="1000"
              placeholder={`New capital INR (keep ₹${toNum(activePortfolio.initial_capital).toLocaleString("en-IN")})`}
              value={resetCapitalInput}
              onChange={(e) => setResetCapitalInput(e.target.value)}
              className="input-terminal num-mono px-3 py-1.5"
            />
            <input
              type="text"
              placeholder="Type RESET to confirm"
              value={resetConfirmText}
              onChange={(e) => setResetConfirmText(e.target.value)}
              className="input-terminal font-mono px-3 py-1.5 uppercase"
              required
            />
            <button
              type="submit"
              disabled={resetBusy || resetConfirmText.trim().toUpperCase() !== "RESET"}
              className="rounded border border-rose-500/50 bg-rose-500/15 px-3 py-1.5 font-semibold text-bear hover:bg-rose-500/25 disabled:opacity-40"
            >
              {resetBusy ? "Resetting..." : "Confirm Virtual Reset"}
            </button>
          </form>
        </div>
      )}

      {/* Open Source Licenses & Mandatory Attributions */}
      <div id="licenses" className="panel p-4 space-y-2.5 text-xs">
        <div className="flex items-center gap-1.5 font-bold uppercase tracking-wider text-ink-secondary">
          <Scale className="h-4 w-4 text-brand" />
          Open Source Licenses & Legal Notice
        </div>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 text-[11px] text-ink-secondary">
          <div className="rounded border border-subtle bg-elevated/40 p-2.5">
            <div className="font-semibold text-ink-primary">
              TradingView Lightweight Charts™ (Apache-2.0)
            </div>
            <p className="mt-1">
              Copyright © 2024 TradingView, Inc. Candlestick, EMA, Volume, and
              Equity Curve charts retain TradingView attribution in compliance with
              the Apache License 2.0.
            </p>
          </div>
          <div className="rounded border border-subtle bg-elevated/40 p-2.5">
            <div className="font-semibold text-ink-primary">
              Core Web & Quant Stack (MIT / Apache-2.0)
            </div>
            <p className="mt-1">
              Next.js (MIT), React (MIT), Tailwind CSS (MIT), Lucide Icons (ISC),
              Supabase JS (MIT), FastAPI (MIT), and Pydantic (MIT). Market data
              comes from configured providers or NSE&apos;s public endpoints.
            </p>
          </div>
        </div>
        <p className="text-[11px] text-ink-muted">
          Disclaimer: Vijay TradeLab is strictly a virtual paper-trading, journaling, and
          quantitative research workbench. No real orders are ever routed to NSE/BSE.
        </p>
      </div>
    </div>
  );
}
