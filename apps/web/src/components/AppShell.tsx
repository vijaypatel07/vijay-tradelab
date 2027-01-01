"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Award,
  BarChart3,
  BookOpen,
  Briefcase,
  Calculator,
  CandlestickChart,
  ChevronDown,
  ChevronRight,
  Compass,
  Filter,
  FlaskConical,
  GitCompare,
  Globe2,
  GripVertical,
  HelpCircle,
  History,
  Layers,
  LayoutDashboard,
  LayoutGrid,
  LineChart,
  LogIn,
  LogOut,
  Menu,
  Moon,
  MoreHorizontal,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Radar,
  Settings,
  ShieldCheck,
  Sliders,
  Sparkles,
  Star,
  Sun,
  User,
  UserPlus,
  Wallet,
  X,
} from "lucide-react";
import { AddMoneyModal } from "@/components/AddMoneyModal";
import { AuthModal } from "@/components/AuthModal";
import { BrandLogo } from "@/components/BrandLogo";
import { GlobalStockSearch } from "@/components/GlobalStockSearch";
import { PortfolioCreateModal } from "@/components/PortfolioCreateModal";
import { useWorkspace } from "@/context/WorkspaceContext";
import { cn } from "@/lib/cn";
import { reorderItems } from "@/lib/workspacePrefs";

interface NavItem {
  id: string;
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  section?: string;
}

/** Clean, non-redundant sidebar information architecture grouped by trading workflow. */
const SIDEBAR_SECTIONS = [
  "Overview",
  "Trading",
  "Screeners",
  "Research",
  "Portfolio",
  "Account",
] as const;

type SidebarSection = (typeof SIDEBAR_SECTIONS)[number];

const SIDEBAR_NAV: Array<NavItem & { section: SidebarSection }> = [
  { id: "home", href: "/", label: "Home", icon: LayoutDashboard, section: "Overview" },
  { id: "markets", href: "/markets", label: "Markets", icon: Globe2, section: "Overview" },
  { id: "mymarket", href: "/my-market", label: "My Market", icon: Compass, section: "Overview" },

  { id: "holdings", href: "/holdings", label: "My Holdings", icon: Layers, section: "Trading" },
  { id: "tradelab", href: "/desk", label: "Trade Lab", icon: CandlestickChart, section: "Trading" },
  { id: "watchlist", href: "/watchlist", label: "Watchlist", icon: Star, section: "Trading" },
  { id: "positionsize", href: "/tools/position-size", label: "Position Size", icon: Calculator, section: "Trading" },
  { id: "scanner", href: "/scanner", label: "Scanner & Alerts", icon: Radar, section: "Trading" },
  { id: "history", href: "/history", label: "Trade History", icon: History, section: "Trading" },

  { id: "screens", href: "/screens", label: "Daily Screens", icon: LayoutGrid, section: "Screeners" },
  { id: "swing", href: "/sp1", label: "Scanner", icon: Sparkles, section: "Screeners" },
  { id: "positional", href: "/sp2", label: "Positional Signals", icon: ShieldCheck, section: "Screeners" },
  { id: "funnerscan", href: "/funner-scan", label: "Funner Scan", icon: Filter, section: "Screeners" },
  { id: "backtest", href: "/backtest", label: "Backtest", icon: FlaskConical, section: "Screeners" },

  { id: "charts", href: "/chart", label: "Charts", icon: LineChart, section: "Research" },
  { id: "verdict", href: "/verdict", label: "Stock Verdict", icon: Award, section: "Research" },
  { id: "compare", href: "/compare", label: "Compare Stocks", icon: GitCompare, section: "Research" },
  { id: "treemap", href: "/treemap", label: "Treemap", icon: LayoutGrid, section: "Research" },
  { id: "strategylab", href: "/strategy-lab", label: "Strategy Lab", icon: Sliders, section: "Research" },

  { id: "analytics", href: "/analytics", label: "Analytics", icon: BarChart3, section: "Portfolio" },
  { id: "journal", href: "/journal", label: "Journal", icon: BookOpen, section: "Portfolio" },

  { id: "settings", href: "/settings", label: "Settings", icon: Settings, section: "Account" },
];

const SIDEBAR_STORAGE_KEY = "vtl_sidebar_collapsed";
const SIDEBAR_ORDER_STORAGE_KEY = "vtl_sidebar_nav_order_v4";
const SIDEBAR_SECTIONS_STORAGE_KEY = "vtl_sidebar_sections_collapsed_v1";

function isActivePath(pathname: string, item: NavItem): boolean {
  if (item.href === "/") return pathname === "/";
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function AppShellInner({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  const {
    theme,
    toggleTheme,
    explainMode,
    toggleExplainMode,
    portfolios,
    activePortfolio,
    activePortfolioId,
    setActivePortfolioId,
    engineWaking,
    accountSessionKind,
    isSignedIn,
    profile,
    marketStatus,
    authModalOpen,
    authModalMode,
    openAuthModal,
    setAuthModalOpen,
    signOut,
  } = useWorkspace();

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [collapsedSections, setCollapsedSections] = useState<Record<string, boolean>>({});
  const [sidebarOrder, setSidebarOrder] = useState<string[]>(() =>
    SIDEBAR_NAV.map((item) => item.id)
  );
  const [dragNavId, setDragNavId] = useState<string | null>(null);
  const [overNavId, setOverNavId] = useState<string | null>(null);
  const [menuQuery, setMenuQuery] = useState("");
  const menuSearchRef = useRef<HTMLInputElement>(null);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [addMoneyOpen, setAddMoneyOpen] = useState(false);
  const profileMenuRef = useRef<HTMLDivElement>(null);

  const orderedSidebarNav = React.useMemo(() => {
    const byId = new Map(SIDEBAR_NAV.map((item) => [item.id, item]));
    return sidebarOrder
      .map((id) => byId.get(id))
      .filter((item): item is NavItem & { section: SidebarSection } => Boolean(item));
  }, [sidebarOrder]);

  const toggleSection = (section: string) => {
    setCollapsedSections((prev) => {
      const next = { ...prev, [section]: !prev[section] };
      try {
        window.localStorage.setItem(SIDEBAR_SECTIONS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  const handleSidebarDrop = (targetId: string) => {
    if (dragNavId && dragNavId !== targetId) {
      const next = reorderItems(sidebarOrder, dragNavId, targetId);
      setSidebarOrder(next);
      try {
        window.localStorage.setItem(SIDEBAR_ORDER_STORAGE_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
    }
    setDragNavId(null);
    setOverNavId(null);
  };

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(SIDEBAR_STORAGE_KEY);
      if (saved === "1") setSidebarCollapsed(true);
      const rawSections = window.localStorage.getItem(SIDEBAR_SECTIONS_STORAGE_KEY);
      if (rawSections) {
        const parsedSec = JSON.parse(rawSections) as unknown;
        if (parsedSec && typeof parsedSec === "object" && !Array.isArray(parsedSec)) {
          setCollapsedSections(parsedSec as Record<string, boolean>);
        }
      }
      const rawOrder = window.localStorage.getItem(SIDEBAR_ORDER_STORAGE_KEY);
      if (rawOrder) {
        const parsed = JSON.parse(rawOrder) as unknown;
        if (Array.isArray(parsed)) {
          const validIds = new Set(SIDEBAR_NAV.map((n) => n.id));
          const cleaned = parsed.filter(
            (id): id is string => typeof id === "string" && validIds.has(id)
          );
          for (const item of SIDEBAR_NAV) {
            if (!cleaned.includes(item.id)) cleaned.push(item.id);
          }
          setSidebarOrder(cleaned);
        }
      }
    } catch {
      /* ignore storage restrictions */
    }
  }, []);

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? "1" : "0");
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  useEffect(() => {
    if (!profileMenuOpen) return;

    function closeOnOutsideClick(event: MouseEvent) {
      const target = event.target as Node;
      if (!profileMenuRef.current?.contains(target)) {
        setProfileMenuOpen(false);
      }
    }

    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setProfileMenuOpen(false);
    }

    document.addEventListener("mousedown", closeOnOutsideClick);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", closeOnOutsideClick);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [profileMenuOpen]);

  useEffect(() => {
    setMobileNavOpen(false);
    setProfileMenuOpen(false);
  }, [pathname]);

  const accountLabel = profile?.display_name || "Trader";
  const accountHandle = profile?.username
    ? `@${profile.username}`
    : accountSessionKind === "SUPABASE"
      ? profile?.email ?? "Cloud"
      : "Sandbox";

  const groupedSidebarNav = React.useMemo(() => {
    const query = menuQuery.trim().toLowerCase();
    const filtered = orderedSidebarNav.filter(
      (item) => !query || item.label.toLowerCase().includes(query)
    );
    return SIDEBAR_SECTIONS.map((section) => ({
      section,
      items: filtered.filter((item) => item.section === section),
    })).filter((g) => g.items.length > 0);
  }, [orderedSidebarNav, menuQuery]);

  return (
    <div className="flex min-h-screen bg-canvas text-ink-primary">
      {/* Desktop collapsible left sidebar (pushes content, never overlaps) */}
      <aside
        aria-label="Sidebar navigation"
        className={cn(
          "no-print sticky top-0 z-30 hidden h-screen shrink-0 flex-col border-r border-subtle bg-surface transition-[width] duration-200 ease-out lg:flex",
          sidebarCollapsed ? "w-[64px]" : "w-[228px]"
        )}
      >
        {/* Brand Header */}
        <div
          className={cn(
            "flex h-14 shrink-0 items-center border-b border-subtle px-3",
            sidebarCollapsed ? "justify-center" : "justify-between"
          )}
        >
          <Link
            href="/"
            aria-label="Vijay TradeLab home"
            className="flex min-w-0 items-center gap-2.5"
          >
            <BrandLogo size={28} className="shrink-0" />
            {!sidebarCollapsed && (
              <span className="min-w-0 leading-tight">
                <span className="block truncate text-[13.5px] font-extrabold tracking-tight text-ink-primary">
                  Vijay TradeLab
                </span>
                <span className="block truncate text-[8.5px] font-bold uppercase tracking-[0.16em] text-brand">
                  Swing · Positional
                </span>
              </span>
            )}
          </Link>
        </div>

        {/* Sidebar quick menu filter */}
        {!sidebarCollapsed && (
          <div className="shrink-0 px-2.5 pt-2">
            <div className="relative">
              <input
                ref={menuSearchRef}
                type="text"
                value={menuQuery}
                onChange={(e) => setMenuQuery(e.target.value)}
                placeholder="Search menus…"
                aria-label="Search sidebar menus"
                className="w-full rounded-lg border border-subtle bg-elevated/80 py-1.5 pl-2.5 pr-7 text-[11px] text-ink-primary placeholder:text-ink-muted focus:border-brand/60 focus:outline-none"
              />
              {menuQuery && (
                <button
                  type="button"
                  onClick={() => setMenuQuery("")}
                  aria-label="Clear menu search"
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-[10px] text-ink-muted hover:text-ink-primary"
                >
                  ×
                </button>
              )}
            </div>
          </div>
        )}

        {/* Collapsible Nav Sections with flush left icon rail */}
        <nav className="flex-1 overflow-y-auto px-2 py-2" aria-label="Primary sidebar">
          <div className="space-y-1.5">
            {groupedSidebarNav.map(({ section, items }) => {
              const isSearching = menuQuery.trim().length > 0;
              const isSectionCollapsed =
                !sidebarCollapsed && !isSearching && Boolean(collapsedSections[section]);

              return (
                <div key={section} className="space-y-0.5">
                  {!sidebarCollapsed && (
                    <button
                      type="button"
                      onClick={() => toggleSection(section)}
                      aria-expanded={!isSectionCollapsed}
                      className="flex w-full items-center justify-between rounded px-2 py-1 text-[9.5px] font-bold uppercase tracking-[0.12em] text-ink-muted transition hover:text-ink-secondary"
                    >
                      <span>{section}</span>
                      {isSectionCollapsed ? (
                        <ChevronRight className="h-3 w-3 opacity-70" />
                      ) : (
                        <ChevronDown className="h-3 w-3 opacity-70" />
                      )}
                    </button>
                  )}

                  {!isSectionCollapsed &&
                    items.map((item) => {
                      const Icon = item.icon;
                      const active = isActivePath(pathname, item);

                      return (
                        <Link
                          key={item.id}
                          href={item.href}
                          draggable
                          onDragStart={(e) => {
                            setDragNavId(item.id);
                            e.dataTransfer.effectAllowed = "move";
                            e.dataTransfer.setData("text/plain", item.id);
                          }}
                          onDragOver={(e) => {
                            e.preventDefault();
                            if (dragNavId && dragNavId !== item.id) {
                              setOverNavId(item.id);
                            }
                          }}
                          onDrop={(e) => {
                            e.preventDefault();
                            handleSidebarDrop(item.id);
                          }}
                          onDragEnd={() => {
                            setDragNavId(null);
                            setOverNavId(null);
                          }}
                          title={sidebarCollapsed ? item.label : "Drag to reorder"}
                          aria-label={item.label}
                          className={cn(
                            "group relative flex items-center rounded-lg text-[12.5px] font-medium transition",
                            sidebarCollapsed
                              ? "justify-center px-0 py-2"
                              : "gap-2.5 px-2.5 py-1.5",
                            active
                              ? "bg-brand/12 font-semibold text-brand"
                              : "text-ink-secondary hover:bg-elevated hover:text-ink-primary",
                            overNavId === item.id && "ring-1 ring-brand/60 bg-brand/5",
                            dragNavId === item.id && "opacity-50"
                          )}
                        >
                          <Icon
                            className={cn(
                              "h-4 w-4 shrink-0 transition",
                              active
                                ? "text-brand"
                                : "text-ink-muted group-hover:text-ink-primary"
                            )}
                          />
                          {!sidebarCollapsed && (
                            <span className="min-w-0 flex-1 truncate">{item.label}</span>
                          )}
                          {!sidebarCollapsed && (
                            <GripVertical
                              className="h-3 w-3 shrink-0 cursor-grab text-ink-muted/50 opacity-0 transition-opacity group-hover:opacity-100 active:cursor-grabbing"
                              aria-hidden="true"
                            />
                          )}
                          {active && !sidebarCollapsed && (
                            <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />
                          )}
                        </Link>
                      );
                    })}
                </div>
              );
            })}
          </div>
        </nav>

        {/* Collapse / Expand toggle */}
        <div className="shrink-0 border-t border-subtle p-2">
          <button
            type="button"
            onClick={toggleSidebar}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            className={cn(
              "flex w-full items-center rounded-lg border border-subtle bg-elevated/60 px-2.5 py-2 text-[11px] font-semibold text-ink-secondary transition hover:border-brand/50 hover:text-brand",
              sidebarCollapsed ? "justify-center" : "justify-between"
            )}
          >
            {!sidebarCollapsed && <span>Collapse sidebar</span>}
            {sidebarCollapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        </div>
      </aside>

      {/* Right column: Topbar + Main Canvas + Footer */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Frosted navy topbar */}
        <header className="no-print sticky top-0 z-20 min-h-14 shrink-0 border-b border-white/10 bg-navy/95 text-white backdrop-blur-md">
          <div className="flex h-14 items-center gap-3 px-4 sm:px-5">
            <button
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              className="rounded-lg p-2 text-[#D5E1F5] transition hover:bg-white/10 hover:text-white lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileNavOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>

            <Link href="/" className="flex items-center gap-2 lg:hidden">
              <BrandLogo size={28} />
              <span className="text-sm font-extrabold tracking-tight text-white">
                Vijay TradeLab
              </span>
            </Link>

            <div className="hidden flex-1 md:block md:max-w-md">
              <GlobalStockSearch variant="palette" />
            </div>

            <div className="ml-auto flex items-center gap-2">
              {marketStatus && (
                <span
                  className="hidden items-center gap-1.5 rounded-full border border-white/15 bg-white/10 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-[#D5E1F5] sm:inline-flex"
                  title={marketStatus.reason}
                >
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      marketStatus.is_open
                        ? "bg-emerald-400 vtl-pulse"
                        : marketStatus.status === "PRE_OPEN"
                          ? "bg-amber-400"
                          : "bg-slate-400"
                    )}
                  />
                  {marketStatus.status.replace("_", " ")}
                </span>
              )}

              <button
                type="button"
                onClick={toggleTheme}
                title={`Theme: ${theme.toUpperCase()} (click to cycle Light → Dark → AMOLED)`}
                aria-label={`Switch theme (current: ${theme})`}
                className="hidden h-9 items-center gap-1.5 rounded-lg border border-white/15 px-2.5 text-[11px] font-semibold text-[#D5E1F5] transition hover:border-white/30 hover:text-gold sm:inline-flex"
              >
                {theme === "light" ? (
                  <Sun className="h-3.5 w-3.5" />
                ) : (
                  <Moon className="h-3.5 w-3.5" />
                )}
                <span>
                  {theme === "amoled" ? "AMOLED" : theme === "dark" ? "Dark" : "Light"}
                </span>
              </button>

              {isSignedIn ? (
                <div className="relative" ref={profileMenuRef}>
                  <button
                    type="button"
                    onClick={() => setProfileMenuOpen((open) => !open)}
                    aria-haspopup="dialog"
                    aria-expanded={profileMenuOpen}
                    aria-controls="profile-workspace-menu"
                    aria-label={`Profile: ${accountLabel}`}
                    className="inline-flex h-9 max-w-[12rem] items-center gap-2 rounded-lg border border-white/15 bg-white/10 px-2.5 text-xs font-semibold text-white transition hover:border-white/30 hover:bg-white/15"
                  >
                    <User className="h-4 w-4 shrink-0 text-gold" />
                    <span className="hidden max-w-28 truncate sm:inline">{accountLabel}</span>
                    <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                  </button>

                  {profileMenuOpen && (
                    <div
                      id="profile-workspace-menu"
                      role="dialog"
                      aria-label="Profile and workspace controls"
                      className="absolute right-0 top-full z-[60] mt-2 max-h-[calc(100vh-4.5rem)] w-[min(20rem,calc(100vw-1.5rem))] overflow-y-auto rounded-xl border border-subtle bg-surface p-3 text-ink-primary shadow-2xl"
                    >
                      <div className="flex items-center gap-2.5 border-b border-subtle pb-3">
                        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-brand/15 text-brand">
                          {accountSessionKind === "LOCAL_SANDBOX" ? (
                            <UserPlus className="h-4 w-4" />
                          ) : (
                            <User className="h-4 w-4" />
                          )}
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-xs font-semibold text-ink-primary">
                            {accountLabel}
                          </div>
                          <div className="truncate font-mono text-[10px] text-ink-muted">
                            {accountHandle}
                          </div>
                        </div>
                      </div>

                      <div className="space-y-3 py-3">
                        <div>
                          <div className="mb-1.5 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                            <span>Book</span>
                            <Link
                              href="/settings"
                              onClick={() => setProfileMenuOpen(false)}
                              className="normal-case tracking-normal text-brand hover:underline"
                            >
                              Settings
                            </Link>
                          </div>
                          <div className="flex gap-1.5">
                            <select
                              aria-label="Active portfolio"
                              value={activePortfolioId}
                              onChange={(event) => setActivePortfolioId(event.target.value)}
                              className="input-terminal min-w-0 flex-1 py-1.5 pl-2 pr-6 text-xs font-medium"
                            >
                              {portfolios.length === 0 ? (
                                <option value="">No book</option>
                              ) : (
                                portfolios.map((portfolio) => (
                                  <option key={portfolio.id} value={portfolio.id}>
                                    {portfolio.name}
                                  </option>
                                ))
                              )}
                            </select>
                            <button
                              type="button"
                              onClick={() => {
                                setProfileMenuOpen(false);
                                setCreateModalOpen(true);
                              }}
                              title="Create new book"
                              aria-label="Create new book"
                              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded border border-subtle bg-elevated text-ink-secondary hover:border-brand/50 hover:text-brand"
                            >
                              <Plus className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>

                        <div className="grid grid-cols-2 gap-2">
                          <Link
                            href="/holdings"
                            onClick={() => setProfileMenuOpen(false)}
                            className="rounded-lg border border-subtle bg-elevated p-2.5 transition hover:border-brand/50"
                          >
                            <div className="mb-1 flex items-center gap-1 text-[10px] text-ink-muted">
                              <Briefcase className="h-3 w-3" />
                              Holdings
                            </div>
                            <div className="text-xs font-bold text-ink-primary">
                              {activePortfolio ? "Open book" : "My holdings"}
                            </div>
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setProfileMenuOpen(false);
                              setAddMoneyOpen(true);
                            }}
                            className="flex flex-col items-start justify-center rounded-lg border border-brand/30 bg-brand/10 p-2.5 text-left transition hover:bg-brand/15"
                          >
                            <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-brand">
                              <Wallet className="h-3 w-3" />
                              Funds
                            </div>
                            <div className="text-xs font-bold text-brand">+ Add Money</div>
                          </button>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-2 border-t border-subtle pt-3">
                        <button
                          type="button"
                          onClick={toggleExplainMode}
                          className={cn(
                            "flex items-center justify-between gap-2 rounded-lg border px-2 py-2 text-[10px] font-medium transition",
                            explainMode
                              ? "border-brand/50 bg-brand/15 text-brand"
                              : "border-subtle bg-elevated text-ink-secondary hover:text-ink-primary"
                          )}
                        >
                          <span className="flex items-center gap-1.5">
                            <HelpCircle className="h-3.5 w-3.5" />
                            Explain
                          </span>
                          <span>{explainMode ? "ON" : "OFF"}</span>
                        </button>
                        <button
                          type="button"
                          onClick={toggleTheme}
                          className="flex items-center justify-between gap-2 rounded-lg border border-subtle bg-elevated px-2 py-2 text-[10px] font-medium text-ink-secondary transition hover:text-ink-primary"
                        >
                          <span className="flex items-center gap-1.5">
                            {theme === "light" ? (
                              <Sun className="h-3.5 w-3.5" />
                            ) : (
                              <Moon className="h-3.5 w-3.5" />
                            )}
                            Theme
                          </span>
                          <span>
                            {theme === "light"
                              ? "Dark"
                              : theme === "dark"
                                ? "AMOLED"
                                : "Light"}
                          </span>
                        </button>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          setProfileMenuOpen(false);
                          setAuthModalOpen(true);
                        }}
                        className="mt-2 flex w-full items-center justify-between rounded-lg border border-subtle px-2.5 py-2 text-left text-[10px] transition hover:border-brand/50 hover:bg-elevated"
                      >
                        <span className="font-semibold text-ink-primary">
                          Switch / create account
                        </span>
                        <span className="text-brand">→</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => {
                          setProfileMenuOpen(false);
                          void signOut();
                        }}
                        className="mt-1.5 flex w-full items-center justify-between rounded-lg border border-rose-500/35 bg-rose-500/10 px-2.5 py-2 text-left text-[10px] font-semibold text-bear transition hover:border-rose-500/60 hover:bg-rose-500/15"
                      >
                        <span>Sign out</span>
                        <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  )}
                </div>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => openAuthModal("SIGNIN")}
                    className="hidden h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-bold text-[#D5E1F5] transition hover:text-gold sm:inline-flex"
                  >
                    <LogIn className="h-3.5 w-3.5" />
                    Log in
                  </button>
                  <button
                    type="button"
                    onClick={() => openAuthModal("SIGNUP")}
                    className="inline-flex h-9 items-center rounded-lg bg-gold px-3.5 text-xs font-extrabold text-navy transition hover:bg-[#ffd87f]"
                  >
                    Sign up free
                  </button>
                </>
              )}
            </div>
          </div>

          {engineWaking && (
            <div className="flex items-center justify-center gap-2 border-t border-amber-400/30 bg-amber-400/15 px-3 py-1.5 text-[11px] font-medium text-gold">
              <span className="h-2 w-2 animate-ping rounded-full bg-amber-300" />
              Waking Quant Engine… cold starts may take up to 30 seconds.
            </div>
          )}
        </header>

        {/* Mobile slide-in drawer */}
        {mobileNavOpen && (
          <div
            className="no-print fixed inset-0 top-16 z-40 bg-black/55 lg:hidden"
            onClick={(e) => {
              if (e.target === e.currentTarget) setMobileNavOpen(false);
            }}
          >
            <nav className="h-full w-72 overflow-y-auto border-r border-subtle bg-surface p-3 shadow-2xl">
              <div className="space-y-0.5">
                {orderedSidebarNav.map((item) => {
                  const Icon = item.icon;
                  const active = isActivePath(pathname, item);
                  return (
                    <Link
                      key={item.id}
                      href={item.href}
                      onClick={() => setMobileNavOpen(false)}
                      className={cn(
                        "flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-xs font-semibold transition",
                        active
                          ? "bg-brand/12 text-brand"
                          : "text-ink-secondary hover:bg-elevated hover:text-ink-primary"
                      )}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <span>{item.label}</span>
                    </Link>
                  );
                })}
              </div>
              <div className="mt-3 space-y-2 border-t border-subtle pt-3">
                <button
                  type="button"
                  onClick={() => {
                    setMobileNavOpen(false);
                    setAuthModalOpen(true);
                  }}
                  className="flex w-full items-center justify-between rounded-lg border border-subtle bg-elevated px-3 py-2 text-xs text-brand"
                >
                  <span>{isSignedIn ? "Manage account" : "Log in / Sign up"}</span>
                  <span className="font-mono">{accountHandle}</span>
                </button>
                <button
                  type="button"
                  onClick={toggleTheme}
                  className="flex w-full items-center justify-between rounded-lg border border-subtle bg-elevated px-3 py-2 text-xs text-ink-secondary"
                >
                  <span>Theme</span>
                  <span className="font-semibold text-brand">
                    {theme === "amoled" ? "AMOLED" : theme === "dark" ? "Dark" : "Light"}
                  </span>
                </button>
              </div>
            </nav>
          </div>
        )}

        {/* Main workspace canvas */}
        <main className="flex-1 overflow-x-hidden p-3 pb-24 sm:p-4 lg:p-5 lg:pb-6">
          {children}
        </main>

        {/* Footer */}
        <footer className="no-print border-t border-subtle bg-surface px-4 pb-24 pt-6 text-ink-muted sm:px-5 lg:pb-6">
          <div className="mx-auto flex max-w-[1480px] flex-col gap-3 text-[11px] leading-relaxed lg:flex-row lg:items-center lg:justify-between">
            <div className="max-w-3xl space-y-1.5">
              <p>
                <strong className="text-ink-primary">Vijay TradeLab · Swing · Positional.</strong>{" "}
                Educational information only, not investment advice. Not a SEBI-registered
                investment adviser or research analyst. Free/delayed data may differ from live
                exchange prices; verify before trading.
              </p>
              <p>
                We&apos;d love to hear your feedback! Please feel free to share your thoughts and
                suggestions with us at{" "}
                <a
                  href="mailto:vijay.patell@outlook.in"
                  className="text-brand hover:underline"
                >
                  vijay.patell@outlook.in
                </a>
                .
              </p>
            </div>
            <p className="shrink-0">
              Charts powered by{" "}
              <a
                href="https://www.tradingview.com/lightweight-charts/"
                target="_blank"
                rel="noopener noreferrer"
                className="text-brand hover:underline"
              >
                TradingView Lightweight Charts™
              </a>{" "}
              (Apache-2.0) ·{" "}
              <Link href="/settings#licenses" className="hover:text-brand">
                Licenses
              </Link>
            </p>
          </div>
        </footer>

        {/* Mobile bottom quick navigation */}
        <nav
          aria-label="Mobile quick navigation"
          className="no-print fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-subtle bg-surface/95 backdrop-blur lg:hidden"
        >
          {[
            { href: "/", label: "Home", icon: LayoutDashboard },
            { href: "/sp1", label: "Swing", icon: Sparkles },
            { href: "/sp2", label: "Positional", icon: ShieldCheck },
            { href: "/chart", label: "Charts", icon: LineChart },
          ].map((item) => {
            const Icon = item.icon;
            const active =
              item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-semibold transition",
                  active ? "text-brand" : "text-ink-muted hover:text-ink-primary"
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
              "flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-semibold transition",
              mobileNavOpen ? "text-brand" : "text-ink-muted hover:text-ink-primary"
            )}
          >
            <MoreHorizontal className="h-4 w-4" />
            <span>More</span>
          </button>
        </nav>
      </div>

      <PortfolioCreateModal
        open={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
      />
      <AddMoneyModal
        open={addMoneyOpen}
        onClose={() => setAddMoneyOpen(false)}
      />
      <AuthModal
        open={authModalOpen}
        initialMode={authModalMode}
        onClose={() => setAuthModalOpen(false)}
      />
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <React.Suspense
      fallback={
        <div className="min-h-screen bg-canvas p-4 text-xs text-ink-primary">
          Loading Vijay TradeLab workspace...
        </div>
      }
    >
      <AppShellInner>{children}</AppShellInner>
    </React.Suspense>
  );
}
