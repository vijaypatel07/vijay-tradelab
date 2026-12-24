"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  Loader2,
  RefreshCw,
  TrendingUp,
} from "lucide-react";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatINR } from "@/lib/format";
import type { MorningBriefResponse, Sp1UniverseId } from "@/types/api";

function regimeTone(label: string): string {
  if (label === "Uptrend") return "bg-emerald-500/15 text-bull border-emerald-500/30";
  if (label === "Caution") return "bg-amber-500/15 text-warn border-amber-500/30";
  if (label === "Correction") return "bg-rose-500/15 text-bear border-rose-500/30";
  return "bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/30";
}

function signed(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined) return "—";
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(digits)}%`;
}

function formatDate(raw?: string | null): string {
  if (!raw) return "—";
  const d = new Date(raw.length === 10 ? `${raw}T00:00:00` : raw);
  if (Number.isNaN(d.getTime())) return raw.slice(0, 10);
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(d);
}

export function MorningBriefCard({
  universe = "nifty500",
  compact = false,
}: {
  universe?: Sp1UniverseId;
  compact?: boolean;
}) {
  const [brief, setBrief] = useState<MorningBriefResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await quantApi.getMorningBrief(universe);
      setBrief(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load the Morning Brief.");
    } finally {
      setLoading(false);
    }
  }, [universe]);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading && !brief) {
    return (
      <section className="ph-card flex items-center justify-center gap-2 py-10 text-xs text-ink-muted">
        <Loader2 className="h-4 w-4 animate-spin text-brand" />
        Building Morning Brief from cached daily bars…
      </section>
    );
  }

  if (error && !brief) {
    return (
      <section className="ph-card flex flex-wrap items-center justify-between gap-2 py-6 text-xs text-ink-muted">
        <span>{error}</span>
        <button
          type="button"
          onClick={() => void load()}
          className="rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white"
        >
          Retry
        </button>
      </section>
    );
  }

  if (!brief) return null;

  const timeline = brief.weekly_timeline ?? [];
  const maxAbs = Math.max(0.5, ...timeline.map((p) => Math.abs(p.change_pct)));
  const newStage2 = brief.new_stage2 ?? [];
  const breakouts = brief.breakouts ?? [];

  if (compact) {
    return (
      <section className="ph-card">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="ph-kicker">Morning Brief · Swing &amp; Positional</div>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <h2 className="text-base font-extrabold tracking-tight">
                Nifty &amp; market health at a glance
              </h2>
              <span
                className={cn(
                  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase",
                  regimeTone(brief.regime_label)
                )}
              >
                {brief.regime_label}
              </span>
              <span className="text-[11px] text-ink-muted">
                {formatDate(brief.as_of_session)} · {brief.universe_label} ·{" "}
                {brief.scanned_count.toLocaleString("en-IN")} stocks scanned
              </span>
            </div>
            <p className="mt-1 text-[11px] text-ink-muted">{brief.regime_note}</p>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/screens"
              className="inline-flex items-center gap-1 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white transition hover:bg-[#175BB5]"
            >
              Open all screens
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
            <button
              type="button"
              onClick={() => void load()}
              disabled={loading}
              aria-label="Refresh Morning Brief"
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-subtle bg-elevated text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-50"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
            </button>
          </div>
        </div>

        <div className="mt-4 grid gap-3 lg:grid-cols-[1.1fr_2fr]">
          <div className="rounded-xl border border-subtle bg-elevated/60 p-3.5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <div className="text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                  Nifty 50
                </div>
                <div className="mt-0.5 flex items-baseline gap-2">
                  <span className="font-mono text-xl font-extrabold tracking-tight">
                    {brief.nifty_close !== null && brief.nifty_close !== undefined
                      ? formatINR(brief.nifty_close)
                      : "—"}
                  </span>
                  <span
                    className={cn(
                      "font-mono text-[11px] font-bold",
                      (brief.nifty_change_pct ?? 0) >= 0 ? "text-bull" : "text-bear"
                    )}
                  >
                    {signed(brief.nifty_change_pct)}
                  </span>
                </div>
              </div>
              <div className="space-y-0.5 text-right text-[10px] font-semibold">
                <div className={brief.nifty_above_sma50 ? "text-bull" : "text-bear"}>
                  {brief.nifty_above_sma50 ? "Above" : "Below"} 50-DMA
                </div>
                <div className={brief.nifty_above_sma200 ? "text-bull" : "text-bear"}>
                  {brief.nifty_above_sma200 ? "Above" : "Below"} 200-DMA
                </div>
              </div>
            </div>
            <div className="mt-2 text-[10px] text-ink-muted">
              {brief.pct_above_sma200.toFixed(1)}% of universe above 200-DMA ·{" "}
              {brief.pct_above_sma50.toFixed(1)}% above 50-DMA
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {[
              { label: "Stage 2", value: brief.stage2_count, href: "/screens?screen=stage2" },
              { label: "New St. 2", value: brief.new_stage2_count, href: "/screens?screen=stage2" },
              { label: "55D Brk", value: brief.breakouts_55d_count, href: "/screens?screen=breakout_55d" },
              { label: "52W Highs", value: brief.high_52w_count, href: "/screens?screen=high_52w" },
              { label: "Vol Shock", value: brief.volume_shockers_count, href: "/screens?screen=volume_shockers" },
              { label: "VCP Bases", value: brief.vcp_count, href: "/screens?screen=vcp_base" },
            ].map((k) => (
              <Link
                key={k.label}
                href={k.href}
                className="rounded-lg border border-subtle bg-elevated/60 px-2.5 py-2 transition hover:border-brand/50 hover:bg-surface"
              >
                <div className="text-[9px] font-bold uppercase tracking-wide text-ink-muted">
                  {k.label}
                </div>
                <div className="mt-0.5 font-mono text-base font-extrabold text-ink-primary">
                  {k.value}
                </div>
              </Link>
            ))}
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="ph-card p-0">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-subtle px-5 py-4">
        <div>
          <div className="ph-kicker">Morning Brief · Swing &amp; Positional</div>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <h2 className="text-lg font-extrabold tracking-tight">
              What changed at the latest close
            </h2>
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase",
                regimeTone(brief.regime_label)
              )}
            >
              {brief.regime_label === "Uptrend" ? (
                <CheckCircle2 className="h-3 w-3" />
              ) : (
                <CircleAlert className="h-3 w-3" />
              )}
              {brief.regime_label}
            </span>
          </div>
          <p className="mt-1 text-xs text-ink-muted">
            {formatDate(brief.as_of_session)} · {brief.universe_label} ·{" "}
            {brief.scanned_count.toLocaleString("en-IN")} stocks scanned · {brief.regime_note}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            href="/screens"
            className="inline-flex items-center gap-1 rounded-lg bg-brand px-3 py-1.5 text-xs font-bold text-white transition hover:bg-[#175BB5]"
          >
            Open all screens
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            aria-label="Refresh Morning Brief"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-subtle bg-elevated text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-50"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          </button>
        </div>
      </div>

      <div className="grid gap-4 p-5 lg:grid-cols-[1fr_1.1fr]">
        {/* Nifty regime + timeline */}
        <div className="space-y-4">
          <div className="rounded-xl border border-subtle bg-elevated/60 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="ph-kicker">Nifty 50 regime</div>
                <div className="mt-1 flex items-baseline gap-2">
                  <span className="font-mono text-2xl font-extrabold tracking-tight">
                    {brief.nifty_close !== null && brief.nifty_close !== undefined
                      ? formatINR(brief.nifty_close)
                      : "—"}
                  </span>
                  <span
                    className={cn(
                      "font-mono text-xs font-bold",
                      (brief.nifty_change_pct ?? 0) >= 0 ? "text-bull" : "text-bear"
                    )}
                  >
                    {signed(brief.nifty_change_pct)}
                  </span>
                </div>
                <div className="mt-1 text-[11px] text-ink-muted">
                  {brief.nifty_dist_from_52w_high_pct !== null &&
                  brief.nifty_dist_from_52w_high_pct !== undefined
                    ? `${brief.nifty_dist_from_52w_high_pct.toFixed(1)}% below 52-week high`
                    : "52-week high unavailable"}
                </div>
              </div>
              <div className="space-y-1 text-right text-[11px] font-semibold">
                <div className={brief.nifty_above_sma50 ? "text-bull" : "text-bear"}>
                  {brief.nifty_above_sma50 ? "Above" : "Below"} 50-DMA{" "}
                  <span className="font-mono text-ink-muted">
                    {brief.nifty_sma50 ? formatINR(brief.nifty_sma50, { decimals: 0 }) : "—"}
                  </span>
                </div>
                <div className={brief.nifty_above_sma200 ? "text-bull" : "text-bear"}>
                  {brief.nifty_above_sma200 ? "Above" : "Below"} 200-DMA{" "}
                  <span className="font-mono text-ink-muted">
                    {brief.nifty_sma200 ? formatINR(brief.nifty_sma200, { decimals: 0 }) : "—"}
                  </span>
                </div>
              </div>
            </div>

            {timeline.length > 0 && (
              <div className="mt-4">
                <div className="mb-2 flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                  <span>52-week weekly timeline</span>
                  <span>Green = week closed up</span>
                </div>
                <div className="flex h-10 items-center gap-[3px]">
                  {timeline.map((w) => {
                    const h = Math.max(3, Math.round((Math.abs(w.change_pct) / maxAbs) * 34));
                    return (
                      <div
                        key={w.week_start}
                        title={`Week of ${w.week_start}: ${signed(w.change_pct)}`}
                        className="flex h-10 flex-1 items-end"
                      >
                        <span
                          className={cn(
                            "block w-full rounded-sm",
                            w.up ? "bg-emerald-500" : "bg-rose-400"
                          )}
                          style={{ height: `${h}px` }}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          {/* Breadth */}
          <div className="rounded-xl border border-subtle bg-elevated/60 p-4">
            <div className="ph-kicker">Market health</div>
            <div className="mt-3 space-y-3">
              {[
                { label: "Above 200-DMA", pct: brief.pct_above_sma200, tone: "bg-brand" },
                { label: "Above 50-DMA", pct: brief.pct_above_sma50, tone: "bg-emerald-500" },
              ].map((row) => (
                <div key={row.label}>
                  <div className="flex items-center justify-between text-[11px] font-semibold">
                    <span className="text-ink-secondary">{row.label}</span>
                    <span className="font-mono text-ink-primary">{row.pct.toFixed(1)}%</span>
                  </div>
                  <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-surface">
                    <div
                      className={cn("h-full rounded-full", row.tone)}
                      style={{ width: `${Math.min(100, Math.max(0, row.pct))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {[
                { label: "Stage 2", value: brief.stage2_count, href: "/screens?screen=stage2" },
                { label: "New in Stage 2", value: brief.new_stage2_count, href: "/screens?screen=stage2" },
                { label: "55D Breakouts", value: brief.breakouts_55d_count, href: "/screens?screen=breakout_55d" },
                { label: "52W Highs", value: brief.high_52w_count, href: "/screens?screen=high_52w" },
                { label: "Volume Shockers", value: brief.volume_shockers_count, href: "/screens?screen=volume_shockers" },
                { label: "VCP Bases", value: brief.vcp_count, href: "/screens?screen=vcp_base" },
                { label: "Swing Pullbacks", value: brief.swing_pullback_count, href: "/screens?screen=swing_pullback" },
                { label: "RS Leaders", value: brief.rs_leaders_count, href: "/screens?screen=rs_leaders" },
              ].map((k) => (
                <Link
                  key={k.label}
                  href={k.href}
                  className="rounded-lg border border-subtle bg-surface px-2.5 py-2 transition hover:border-brand/50"
                >
                  <div className="text-[10px] font-semibold uppercase tracking-wide text-ink-muted">
                    {k.label}
                  </div>
                  <div className="mt-0.5 font-mono text-lg font-extrabold text-ink-primary">
                    {k.value}
                  </div>
                </Link>
              ))}
            </div>
          </div>
        </div>

        {/* Right column lists */}
        <div className="space-y-4">
          <div className="rounded-xl border border-subtle bg-elevated/60 p-4">
            <div className="mb-2 flex items-center justify-between">
              <div className="ph-kicker">Leading sectors · 1-month strength</div>
            </div>
            {brief.leading_sectors.length === 0 ? (
              <p className="text-xs text-ink-muted">Sector data is unavailable.</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {brief.leading_sectors.map((sec) => (
                  <span
                    key={sec.industry}
                    className="inline-flex items-center gap-1.5 rounded-full border border-subtle bg-surface px-2.5 py-1 text-[11px] font-semibold"
                  >
                    <span className="text-ink-primary">{sec.industry}</span>
                    <span
                      className={cn(
                        "font-mono",
                        (sec.avg_change_1m_pct ?? 0) >= 0 ? "text-bull" : "text-bear"
                      )}
                    >
                      {signed(sec.avg_change_1m_pct, 1)}
                    </span>
                    <span className="text-ink-muted">{sec.stage2_share_pct.toFixed(0)}% St.2</span>
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-xl border border-subtle bg-elevated/60 p-4">
              <div className="mb-2 flex items-center gap-1.5">
                <TrendingUp className="h-3.5 w-3.5 text-bull" />
                <span className="text-xs font-extrabold">New in Stage 2</span>
              </div>
              {newStage2.length === 0 ? (
                <p className="text-xs text-ink-muted">No new Stage 2 entries in the last 14 days.</p>
              ) : (
                <ul className="space-y-1.5">
                  {newStage2.slice(0, 6).map((s) => (
                    <li key={s.symbol}>
                      <Link
                        href={`/chart?symbol=${encodeURIComponent(s.symbol)}&exchange=NSE`}
                        className="flex items-center justify-between gap-2 rounded-md px-1.5 py-1 text-xs transition hover:bg-surface"
                      >
                        <span className="min-w-0">
                          <span className="block truncate font-mono font-bold text-ink-primary">
                            {s.symbol}
                          </span>
                          <span className="block truncate text-[10px] text-ink-muted">
                            {s.stage2_since ? `Since ${s.stage2_since}` : s.company_name}
                          </span>
                        </span>
                        <span className="shrink-0 rounded-full bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] font-bold text-bull">
                          RS {s.rs_rating !== null && s.rs_rating !== undefined ? Math.round(s.rs_rating) : "—"}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-subtle bg-elevated/60 p-4">
              <div className="mb-2 flex items-center gap-1.5">
                <ArrowUpRight className="h-3.5 w-3.5 text-brand" />
                <span className="text-xs font-extrabold">55-Day Breakouts</span>
              </div>
              {breakouts.length === 0 ? (
                <p className="text-xs text-ink-muted">No stocks closed above their 55-day high.</p>
              ) : (
                <ul className="space-y-1.5">
                  {breakouts.slice(0, 6).map((s) => (
                    <li key={s.symbol}>
                      <Link
                        href={`/chart?symbol=${encodeURIComponent(s.symbol)}&exchange=NSE`}
                        className="flex items-center justify-between gap-2 rounded-md px-1.5 py-1 text-xs transition hover:bg-surface"
                      >
                        <span className="min-w-0">
                          <span className="block truncate font-mono font-bold text-ink-primary">
                            {s.symbol}
                          </span>
                          <span className="block truncate text-[10px] text-ink-muted">
                            {s.breakout_above_pct !== null && s.breakout_above_pct !== undefined
                              ? `${s.breakout_above_pct.toFixed(1)}% above 55D high`
                              : s.company_name}
                          </span>
                        </span>
                        <span
                          className={cn(
                            "shrink-0 rounded-full px-2 py-0.5 font-mono text-[10px] font-bold",
                            s.breakout_strong_volume
                              ? "bg-emerald-500/15 text-bull"
                              : "bg-elevated text-ink-muted"
                          )}
                        >
                          {s.rel_volume_50d !== null && s.rel_volume_50d !== undefined
                            ? `${s.rel_volume_50d.toFixed(1)}×`
                            : "—"}
                        </span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
