import type { UserPreferences } from "@/types/api";

export interface NavTabDefinition {
  id: string;
  href: string;
  label: string;
  shortLabel: string;
  locked?: boolean;
}

export const TAB_DEFINITIONS: NavTabDefinition[] = [
  { id: "overview", href: "/", label: "Overview", shortLabel: "Home" },
  { id: "markets", href: "/markets", label: "Markets", shortLabel: "Markets" },
  { id: "chart", href: "/chart", label: "Charts", shortLabel: "Charts" },
  { id: "desk", href: "/desk", label: "Trade Terminal", shortLabel: "Trade" },
  { id: "derivatives", href: "/derivatives", label: "F&O Options", shortLabel: "F&O" },
  { id: "holdings", href: "/holdings", label: "My Holdings", shortLabel: "Holdings" },
  { id: "history", href: "/history", label: "Trade History", shortLabel: "History" },
  { id: "watchlist", href: "/watchlist", label: "Watchlist", shortLabel: "Watchlist" },
  { id: "portfolio", href: "/portfolio", label: "Portfolio", shortLabel: "Portfolio" },
  { id: "journal", href: "/journal", label: "Journal", shortLabel: "Journal" },
  { id: "scanner", href: "/scanner", label: "Scanner", shortLabel: "Scanner" },
  { id: "analytics", href: "/analytics", label: "Analytics", shortLabel: "Analytics" },
  { id: "backtest", href: "/backtest", label: "Backtesting", shortLabel: "Backtest" },
  { id: "admin", href: "/admin", label: "System & Admin", shortLabel: "Admin" },
  {
    id: "settings",
    href: "/settings",
    label: "Profile & Settings",
    shortLabel: "Settings",
    locked: true,
  },
];

export const DEFAULT_TAB_ORDER: string[] = TAB_DEFINITIONS.map((t) => t.id);
export const DEFAULT_DESK_PANEL_ORDER: string[] = [
  "watchlist",
  "chart",
  "order_ticket",
];
export const DEFAULT_OVERVIEW_PANEL_ORDER: string[] = [
  "kpis",
  "equity_curve",
  "positions",
  "orders",
  "journal",
];

export const DEFAULT_USER_PREFERENCES: UserPreferences = {
  theme: "dark",
  nav_layout: "top_tabs",
  compact_density: "compact",
  beginner_explain_mode: true,
  preferred_market: "NSE",
  tab_order: [...DEFAULT_TAB_ORDER],
  hidden_tabs: [],
  pinned_symbol_tabs: ["RELIANCE", "TCS"],
  desk_panel_order: [...DEFAULT_DESK_PANEL_ORDER],
  overview_panel_order: [...DEFAULT_OVERVIEW_PANEL_ORDER],
  default_charge_profile: "NSE_CNC",
  default_slippage_bps: 5,
  default_timeframe: "1d",
  default_order_type: "MARKET",
  data_refresh_seconds: 30,
  notifications_enabled: true,
  default_portfolio_id: null,
};

export function normalizeOrderedIds(
  values: readonly string[] | null | undefined,
  defaults: readonly string[]
): string[] {
  const allowed = new Set(defaults);
  const seen = new Set<string>();
  const out: string[] = [];

  for (const raw of values ?? []) {
    const id = String(raw).trim().toLowerCase();
    if (allowed.has(id) && !seen.has(id)) {
      seen.add(id);
      out.push(id);
    }
  }
  for (const def of defaults) {
    if (!seen.has(def)) {
      seen.add(def);
      out.push(def);
    }
  }
  return out;
}

export function reorderItems(
  items: readonly string[],
  sourceId: string,
  targetId: string
): string[] {
  if (!sourceId || !targetId || sourceId === targetId) {
    return [...items];
  }
  const fromIdx = items.indexOf(sourceId);
  const toIdx = items.indexOf(targetId);
  if (fromIdx === -1 || toIdx === -1) {
    return [...items];
  }
  const next = [...items];
  const [moved] = next.splice(fromIdx, 1);
  next.splice(toIdx, 0, moved);
  return next;
}

export function moveItemByOffset(
  items: readonly string[],
  itemId: string,
  offset: -1 | 1
): string[] {
  const idx = items.indexOf(itemId);
  if (idx === -1) return [...items];
  const targetIdx = idx + offset;
  if (targetIdx < 0 || targetIdx >= items.length) return [...items];
  const next = [...items];
  const [moved] = next.splice(idx, 1);
  next.splice(targetIdx, 0, moved);
  return next;
}

export function normalizeUserPreferences(
  raw?: Partial<UserPreferences> | null
): UserPreferences {
  const hiddenSet = new Set(
    (raw?.hidden_tabs ?? [])
      .map((t) => String(t).trim().toLowerCase())
      .filter((t) => DEFAULT_TAB_ORDER.includes(t) && t !== "settings")
  );

  const pinnedSeen = new Set<string>();
  const pinnedSymbols: string[] = [];
  for (const rawSym of raw?.pinned_symbol_tabs ?? DEFAULT_USER_PREFERENCES.pinned_symbol_tabs) {
    const sym = String(rawSym).trim().toUpperCase();
    if (sym && sym.length <= 20 && !pinnedSeen.has(sym)) {
      pinnedSeen.add(sym);
      pinnedSymbols.push(sym);
    }
  }

  return {
    theme: raw?.theme === "light" ? "light" : "dark",
    nav_layout:
      raw?.nav_layout === "top_tabs" ||
      raw?.nav_layout === "sidebar" ||
      raw?.nav_layout === "both"
        ? raw.nav_layout
        : "top_tabs",
    compact_density:
      raw?.compact_density === "comfortable" ? "comfortable" : "compact",
    beginner_explain_mode:
      typeof raw?.beginner_explain_mode === "boolean"
        ? raw.beginner_explain_mode
        : true,
    preferred_market:
      raw?.preferred_market === "BSE" || raw?.preferred_market === "BOTH"
        ? raw.preferred_market
        : "NSE",
    tab_order: normalizeOrderedIds(raw?.tab_order, DEFAULT_TAB_ORDER),
    hidden_tabs: Array.from(hiddenSet),
    pinned_symbol_tabs: pinnedSymbols.slice(0, 10),
    desk_panel_order: normalizeOrderedIds(
      raw?.desk_panel_order,
      DEFAULT_DESK_PANEL_ORDER
    ),
    overview_panel_order: normalizeOrderedIds(
      raw?.overview_panel_order,
      DEFAULT_OVERVIEW_PANEL_ORDER
    ),
    default_charge_profile:
      raw?.default_charge_profile === "NSE_MIS" ||
      raw?.default_charge_profile === "RAW"
        ? raw.default_charge_profile
        : "NSE_CNC",
    default_slippage_bps: (() => {
      const parsed = Number(raw?.default_slippage_bps);
      if (Number.isFinite(parsed)) {
        return Math.min(200, Math.max(0, parsed));
      }
      return 5;
    })(),
    default_timeframe:
      raw?.default_timeframe === "1m" ||
      raw?.default_timeframe === "5m" ||
      raw?.default_timeframe === "15m" ||
      raw?.default_timeframe === "30m" ||
      raw?.default_timeframe === "1h" ||
      raw?.default_timeframe === "1d" ||
      raw?.default_timeframe === "1wk" ||
      raw?.default_timeframe === "1mo"
        ? raw.default_timeframe
        : "1d",
    default_order_type:
      raw?.default_order_type === "LIMIT" ||
      raw?.default_order_type === "STOP" ||
      raw?.default_order_type === "STOP_LIMIT"
        ? raw.default_order_type
        : "MARKET",
    data_refresh_seconds:
      typeof raw?.data_refresh_seconds === "number" &&
      raw.data_refresh_seconds >= 0 &&
      raw.data_refresh_seconds <= 300
        ? raw.data_refresh_seconds
        : 30,
    notifications_enabled:
      typeof raw?.notifications_enabled === "boolean"
        ? raw.notifications_enabled
        : true,
    default_portfolio_id: raw?.default_portfolio_id ?? null,
  };
}
