"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart3,
  BookOpen,
  Briefcase,
  CandlestickChart,
  ChevronDown,
  FlaskConical,
  Globe2,
  HelpCircle,
  History,
  Layers,
  LayoutDashboard,
  LineChart,
  LogIn,
  Menu,
  Moon,
  MoreHorizontal,
  Plus,
  Radar,
  Settings,
  ShieldCheck,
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

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const PRIMARY_NAV: NavItem[] = [
  { href: "/", label: "Home", icon: LayoutDashboard },
  { href: "/sp1", label: "Swing Screener", icon: Sparkles },
  { href: "/sp2", label: "Positional Signals", icon: ShieldCheck },
  { href: "/markets", label: "Markets", icon: Globe2 },
  { href: "/chart", label: "Charts", icon: LineChart },
  { href: "/backtest", label: "Backtest", icon: FlaskConical },
  { href: "/desk", label: "Paper Trade", icon: CandlestickChart },
];

const MORE_NAV: Array<NavItem & { description: string }> = [
  { href: "/watchlist", label: "Watchlist", icon: Star, description: "Track swing & positional candidates" },
  { href: "/scanner", label: "Scanner & Alerts", icon: Radar, description: "RSI, EMA, volume & MACD filters" },
  { href: "/holdings", label: "My Holdings", icon: Layers, description: "Open positions & virtual cash" },
  { href: "/history", label: "Trade History", icon: History, description: "Every paper trade you placed" },
  { href: "/journal", label: "Journal", icon: BookOpen, description: "Trade notes & playbook rules" },
  { href: "/analytics", label: "Analytics", icon: BarChart3, description: "Performance, win rate & drawdown" },
  { href: "/settings", label: "Profile & Settings", icon: Settings, description: "Workspace, theme & account" },
];

const ALL_MOBILE_LINKS: NavItem[] = [...PRIMARY_NAV, ...MORE_NAV];

function isActivePath(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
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
    setAuthModalOpen,
  } = useWorkspace();

  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [moreMenuOpen, setMoreMenuOpen] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [addMoneyOpen, setAddMoneyOpen] = useState(false);
  const profileMenuRef = useRef<HTMLDivElement>(null);
  const moreMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!profileMenuOpen && !moreMenuOpen) return;

    function closeOnOutsideClick(event: MouseEvent) {
      const target = event.target as Node;
      if (profileMenuOpen && !profileMenuRef.current?.contains(target)) {
        setProfileMenuOpen(false);
      }
      if (moreMenuOpen && !moreMenuRef.current?.contains(target)) {
        setMoreMenuOpen(false);
      }
    }

    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setProfileMenuOpen(false);
        setMoreMenuOpen(false);
      }
    }

    document.addEventListener("mousedown", closeOnOutsideClick);
    window.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("mousedown", closeOnOutsideClick);
      window.removeEventListener("keydown", closeOnEscape);
    };
  }, [profileMenuOpen, moreMenuOpen]);

  useEffect(() => {
    setMobileNavOpen(false);
    setProfileMenuOpen(false);
    setMoreMenuOpen(false);
  }, [pathname]);

  const accountLabel = profile?.display_name || "Trader";
  const accountHandle = profile?.username
    ? `@${profile.username}`
    : accountSessionKind === "SUPABASE"
      ? profile?.email ?? "Cloud"
      : "Sandbox";

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink-primary">
      {/* Frosted navy top navigation */}
      <header className="no-print sticky top-0 z-40 bg-navy/95 text-white shadow-[0_8px_24px_rgba(10,31,68,0.18)] backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[1280px] items-center gap-3 px-4 sm:px-6">
          <button
            type="button"
            onClick={() => setMobileNavOpen((v) => !v)}
            className="rounded-lg p-2 text-[#D5E1F5] transition hover:bg-white/10 hover:text-white lg:hidden"
            aria-label="Toggle navigation"
          >
            {mobileNavOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>

          <Link
            href="/"
            aria-label="Vijay TradeLab home"
            className="group flex shrink-0 items-center gap-2.5"
          >
            <BrandLogo size={32} className="transition-transform duration-150 group-hover:scale-105" />
            <span className="leading-tight">
              <span className="block whitespace-nowrap text-[15px] font-extrabold tracking-tight text-white">
                Vijay TradeLab
              </span>
              <span className="block whitespace-nowrap text-[9px] font-bold uppercase tracking-[0.16em] text-gold">
                Swing · Positional
              </span>
            </span>
          </Link>

          <nav className="ml-2 hidden items-center gap-1 lg:flex" aria-label="Primary">
            {PRIMARY_NAV.map((item) => {
              const active = isActivePath(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "rounded-lg px-2.5 py-2 text-[13px] font-semibold transition",
                    active
                      ? "bg-white/10 text-gold"
                      : "text-[#D5E1F5] hover:bg-white/5 hover:text-gold"
                  )}
                >
                  {item.label}
                </Link>
              );
            })}

            <div className="relative" ref={moreMenuRef}>
              <button
                type="button"
                onClick={() => setMoreMenuOpen((open) => !open)}
                aria-haspopup="menu"
                aria-expanded={moreMenuOpen}
                className={cn(
                  "inline-flex items-center gap-1 rounded-lg px-2.5 py-2 text-[13px] font-semibold transition",
                  MORE_NAV.some((i) => isActivePath(pathname, i.href))
                    ? "bg-white/10 text-gold"
                    : "text-[#D5E1F5] hover:bg-white/5 hover:text-gold"
                )}
              >
                More
                <ChevronDown className={cn("h-3.5 w-3.5 transition", moreMenuOpen && "rotate-180")} />
              </button>
              {moreMenuOpen && (
                <div
                  role="menu"
                  className="absolute left-0 top-full z-50 mt-2 w-72 rounded-xl border border-subtle bg-surface p-2 text-ink-primary shadow-2xl"
                >
                  {MORE_NAV.map((item) => {
                    const Icon = item.icon;
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        role="menuitem"
                        className="flex items-start gap-2.5 rounded-lg px-2.5 py-2 transition hover:bg-elevated"
                      >
                        <Icon className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
                        <span className="min-w-0">
                          <span className="block text-xs font-bold text-ink-primary">{item.label}</span>
                          <span className="block text-[11px] text-ink-muted">{item.description}</span>
                        </span>
                      </Link>
                    );
                  })}
                </div>
              )}
            </div>
          </nav>

          <div className="ml-auto flex items-center gap-2">
            <div className="hidden md:block">
              <GlobalStockSearch variant="palette" />
            </div>

            {marketStatus && (
              <span
                className="hidden items-center gap-1.5 rounded-full border border-white/15 bg-white/10 px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-[#D5E1F5] xl:inline-flex"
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
              className="hidden h-9 items-center gap-1 rounded-lg border border-white/15 px-2.5 text-[11px] font-semibold text-[#D5E1F5] transition hover:border-white/30 hover:text-gold sm:inline-flex"
            >
              {theme === "light" ? (
                <Sun className="h-3.5 w-3.5" />
              ) : (
                <Moon className="h-3.5 w-3.5" />
              )}
              <span className="hidden xl:inline">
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
                          {theme === "dark" ? (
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
                  </div>
                )}
              </div>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => setAuthModalOpen(true)}
                  className="hidden h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-bold text-[#D5E1F5] transition hover:text-gold sm:inline-flex"
                >
                  <LogIn className="h-3.5 w-3.5" />
                  Log in
                </button>
                <button
                  type="button"
                  onClick={() => setAuthModalOpen(true)}
                  className="inline-flex h-9 items-center rounded-lg bg-gold px-3.5 text-xs font-extrabold text-navy transition hover:bg-[#ffd87f]"
                >
                  Sign up free
                </button>
              </>
            )}
          </div>
        </div>

        {/* Cold-start / engine notice */}
        {engineWaking && (
          <div className="flex items-center justify-center gap-2 border-t border-amber-400/30 bg-amber-400/15 px-3 py-1.5 text-[11px] font-medium text-gold">
            <span className="h-2 w-2 animate-ping rounded-full bg-amber-300" />
            Waking Quant Engine… cold starts may take up to 30 seconds.
          </div>
        )}
      </header>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div className="no-print fixed inset-0 top-16 z-30 bg-black/50 lg:hidden">
          <nav className="h-full w-72 overflow-y-auto border-r border-subtle bg-surface p-3">
            <div className="space-y-1">
              {ALL_MOBILE_LINKS.map((item) => {
                const Icon = item.icon;
                const active = isActivePath(pathname, item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setMobileNavOpen(false)}
                    className={cn(
                      "flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-xs font-semibold transition",
                      active
                        ? "bg-brand/10 text-brand"
                        : "text-ink-secondary hover:bg-elevated hover:text-ink-primary"
                    )}
                  >
                    <Icon className="h-4 w-4" />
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
      <main className="flex-1 overflow-x-hidden p-4 pb-24 sm:p-6 lg:p-8 lg:pb-8">
        {children}
      </main>

      {/* Phoenix-style footer */}
      <footer className="no-print border-t border-subtle bg-surface px-4 pb-24 pt-10 text-ink-muted sm:px-6 lg:pb-10">
        <div className="mx-auto max-w-[1280px]">
          <div className="grid gap-8 md:grid-cols-2 lg:grid-cols-4">
            <div>
              <div className="flex items-center gap-2.5">
                <BrandLogo size={30} />
                <div>
                  <div className="text-sm font-extrabold tracking-tight text-ink-primary">
                    Vijay TradeLab
                  </div>
                  <div className="text-[10px] font-bold uppercase tracking-[0.14em] text-brand">
                    Swing · Positional
                  </div>
                </div>
              </div>
              <p className="mt-3 max-w-xs text-xs leading-relaxed">
                An NSE research workspace for swing (2–15 sessions) and positional
                (weeks to months) traders. Screen, backtest and practise on paper
                before risking real money.
              </p>
            </div>

            <div>
              <h3 className="mb-3 text-[11px] font-bold uppercase tracking-wider text-ink-primary">
                Swing &amp; Positional
              </h3>
              <ul className="space-y-2 text-xs">
                <li><Link href="/sp1" className="hover:text-brand">S&amp;P1 AI Stock Screener</Link></li>
                <li><Link href="/sp2" className="hover:text-brand">S&amp;P2 Swing &amp; Positional Signals</Link></li>
                <li><Link href="/chart" className="hover:text-brand">Live Charts</Link></li>
                <li><Link href="/backtest" className="hover:text-brand">Strategy Backtesting</Link></li>
                <li><Link href="/desk" className="hover:text-brand">Paper Trading Desk</Link></li>
              </ul>
            </div>

            <div>
              <h3 className="mb-3 text-[11px] font-bold uppercase tracking-wider text-ink-primary">
                Tools
              </h3>
              <ul className="space-y-2 text-xs">
                <li><Link href="/markets" className="hover:text-brand">Market Overview</Link></li>
                <li><Link href="/scanner" className="hover:text-brand">Scanner &amp; Alerts</Link></li>
                <li><Link href="/watchlist" className="hover:text-brand">Watchlist</Link></li>
                <li><Link href="/holdings" className="hover:text-brand">Holdings</Link></li>
                <li><Link href="/journal" className="hover:text-brand">Trade Journal</Link></li>
                <li><Link href="/analytics" className="hover:text-brand">Analytics</Link></li>
              </ul>
            </div>

            <div>
              <h3 className="mb-3 text-[11px] font-bold uppercase tracking-wider text-ink-primary">
                Account
              </h3>
              <ul className="space-y-2 text-xs">
                <li><Link href="/settings" className="hover:text-brand">Profile &amp; Settings</Link></li>
                <li><Link href="/history" className="hover:text-brand">Trade History</Link></li>
                <li>
                  <button
                    type="button"
                    onClick={() => setAuthModalOpen(true)}
                    className="text-left hover:text-brand"
                  >
                    {isSignedIn ? "Manage account" : "Log in / Sign up free"}
                  </button>
                </li>
              </ul>
            </div>
          </div>

          <div className="mt-8 flex flex-col gap-3 border-t border-subtle pt-5 text-[11px] leading-relaxed lg:flex-row lg:items-center lg:justify-between">
            <p className="max-w-3xl">
              Educational information only, not investment advice. Vijay TradeLab is a
              research and paper-trading tool, not a SEBI-registered investment adviser
              or research analyst. Data from NSE and our own calculations; verify
              before trading.
            </p>
            <p className="shrink-0">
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
              <Link href="/settings#licenses" className="hover:text-brand">
                Licenses
              </Link>
            </p>
          </div>
        </div>
      </footer>

      {/* Mobile bottom navigation */}
      <nav
        aria-label="Mobile quick navigation"
        className="no-print fixed inset-x-0 bottom-0 z-40 grid grid-cols-5 border-t border-subtle bg-surface/95 backdrop-blur lg:hidden"
      >
        {[
          { href: "/", label: "Home", icon: LayoutDashboard },
          { href: "/sp1", label: "Swing", icon: Sparkles },
          { href: "/sp2", label: "Positional", icon: ShieldCheck },
          { href: "/chart", label: "Chart", icon: LineChart },
        ].map((item) => {
          const Icon = item.icon;
          const isActive = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-semibold transition",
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
            "flex flex-col items-center justify-center gap-0.5 py-2 text-[10px] font-semibold transition",
            mobileNavOpen ? "text-brand" : "text-ink-muted hover:text-ink-primary"
          )}
        >
          <MoreHorizontal className="h-4 w-4" />
          <span>More</span>
        </button>
      </nav>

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
