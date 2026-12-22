"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Sparkles } from "lucide-react";
import { cn } from "@/lib/cn";
import { formatINR, toNum } from "@/lib/format";
import type {
  MarketIndexSnapshot,
  QuoteSnapshot,
  Sp1ScreenerHit,
  Sp1ScreenerResponse,
} from "@/types/api";

interface MarketStory {
  id: string;
  kicker: string;
  title: string;
  pill: string;
  tone: "bull" | "bear" | "neutral";
  metric: string;
  sub: string;
  read: string;
  barPct?: number;
  symbol?: string;
  exchange?: "NSE" | "BSE";
}

interface MarketStoriesCarouselProps {
  moodScore: number;
  moodLabel: string;
  indices: MarketIndexSnapshot[];
  movers: QuoteSnapshot[];
  scan: Sp1ScreenerResponse | null;
  onSelectSymbol?: (symbol: string, exchange: "NSE" | "BSE") => void;
}

export function MarketStoriesCarousel({
  moodScore,
  moodLabel,
  indices,
  movers,
  scan,
  onSelectSymbol,
}: MarketStoriesCarouselProps) {
  const trackRef = useRef<HTMLDivElement>(null);
  const [paused, setPaused] = useState(false);
  const [activeIdx, setActiveIdx] = useState(0);

  const stories = useMemo<MarketStory[]>(() => {
    const items = scan?.items ?? [];
    const adv = movers.filter((m) => toNum(m.change_pct) > 0).length;
    const dec = movers.filter((m) => toNum(m.change_pct) < 0).length;
    const breadthPct = adv + dec > 0 ? Math.round((adv / (adv + dec)) * 100) : 50;

    const nifty = indices.find((i) => /nifty\s*50/i.test(i.name));
    const niftyChg = nifty ? toNum(nifty.change_pct) : 0;

    const topPick: Sp1ScreenerHit | undefined = [...items].sort(
      (a, b) => b.best_score - a.best_score
    )[0];
    const volLeader: Sp1ScreenerHit | undefined = [...items]
      .filter((i) => i.rel_volume !== null && i.rel_volume !== undefined)
      .sort((a, b) => (b.rel_volume ?? 0) - (a.rel_volume ?? 0))[0];

    const sectorCounts = new Map<string, number>();
    for (const it of items) {
      if (it.industry) {
        sectorCounts.set(it.industry, (sectorCounts.get(it.industry) ?? 0) + 1);
      }
    }
    const leadSector = Array.from(sectorCounts.entries()).sort((a, b) => b[1] - a[1])[0];

    const rrValues = items
      .map((i) => i.risk_reward)
      .filter((v) => Number.isFinite(v) && v > 0)
      .sort((a, b) => a - b);
    const medianRR =
      rrValues.length > 0 ? rrValues[Math.floor(rrValues.length / 2)] : 0;

    const list: MarketStory[] = [
      {
        id: "bias",
        kicker: "01 · TODAY'S BIAS",
        title:
          moodScore >= 60
            ? "Risk-on tape favours breakout & trend setups"
            : moodScore >= 42
              ? "Selective market — stick to high-score pullbacks"
              : "Defensive tape — trim risk and wait for confirmation",
        pill: moodLabel,
        tone: moodScore >= 55 ? "bull" : moodScore >= 42 ? "neutral" : "bear",
        metric: `${moodScore}/100`,
        sub: nifty
          ? `NIFTY 50 ${niftyChg >= 0 ? "+" : "−"}${Math.abs(niftyChg).toFixed(2)}% · Breadth ${breadthPct}%`
          : `Liquid breadth ${breadthPct}% advancing`,
        read:
          moodScore >= 55
            ? "Full standard risk per trade allowed on A+ swing & positional setups."
            : "Cut position size or focus only on strongest relative-strength names.",
        barPct: moodScore,
      },
      {
        id: "top-setup",
        kicker: "02 · TOP S&P1 SETUP",
        title: topPick
          ? `${topPick.symbol} leads the scan (${topPick.primary_horizon})`
          : "Run S&P1 scan to surface top setup",
        pill: topPick ? `Score ${topPick.best_score.toFixed(1)}` : "Pending",
        tone: topPick ? "bull" : "neutral",
        metric: topPick ? formatINR(topPick.last_price) : "—",
        sub: topPick
          ? `SL ${formatINR(topPick.stop_loss)} · T1 ${formatINR(topPick.target_1)} · 1:${topPick.risk_reward.toFixed(2)}`
          : "Nifty 500 daily close rules",
        read: topPick
          ? `${topPick.company_name} clears technical + mood filters with a defined risk plan.`
          : "Click refresh or open /sp1 to run a fresh universe scan.",
        barPct: topPick ? Math.min(100, Math.round(topPick.best_score)) : 0,
        symbol: topPick?.symbol,
        exchange: topPick?.exchange,
      },
      {
        id: "vol-surge",
        kicker: "03 · VOLUME SURGE",
        title: volLeader
          ? `${volLeader.symbol} shows unusual participation`
          : "Watching for volume breakouts",
        pill:
          volLeader && volLeader.rel_volume
            ? `${volLeader.rel_volume.toFixed(2)}× Vol`
            : "EOD",
        tone: volLeader ? "bull" : "neutral",
        metric: volLeader ? formatINR(volLeader.last_price) : "—",
        sub: volLeader
          ? `${volLeader.primary_horizon} · Score ${volLeader.best_score.toFixed(1)}`
          : "Relative volume vs 20-day average",
        read: volLeader
          ? "Strong volume expansion confirms institutional accumulation on daily bars."
          : "High relative volume separates genuine breakouts from fakeouts.",
        barPct: volLeader?.rel_volume
          ? Math.min(100, Math.round((volLeader.rel_volume / 3) * 100))
          : 0,
        symbol: volLeader?.symbol,
        exchange: volLeader?.exchange,
      },
      {
        id: "sector",
        kicker: "04 · LEADING SECTOR",
        title: leadSector
          ? `${leadSector[0]} drives BUY signals`
          : "Sector rotation tracker",
        pill: leadSector ? `${leadSector[1]} setups` : "Tracking",
        tone: leadSector ? "bull" : "neutral",
        metric: leadSector ? `${leadSector[1]} / ${items.length}` : "—",
        sub: leadSector
          ? `${Math.round((leadSector[1] / Math.max(1, items.length)) * 100)}% share of current BUY list`
          : "Grouping Nifty 500 BUY signals by industry",
        read: leadSector
          ? `Swing and positional trades perform best when aligned with leading sectors.`
          : "Sector clustering helps avoid over-concentration in a single theme.",
        barPct: leadSector
          ? Math.min(100, Math.round((leadSector[1] / Math.max(1, items.length)) * 100))
          : 0,
      },
      {
        id: "rr",
        kicker: "05 · BREADTH & R:R",
        title: `${adv} advancing vs ${dec} declining movers`,
        pill: medianRR > 0 ? `Med 1:${medianRR.toFixed(2)}` : "Risk Plan",
        tone: breadthPct >= 55 ? "bull" : breadthPct <= 45 ? "bear" : "neutral",
        metric: `${breadthPct}%`,
        sub: `Liquid breadth · ${scan?.positional_buy_count ?? 0} positional · ${scan?.swing_buy_count ?? 0} swing`,
        read: "Focus on setups with risk-reward ≥ 1:2 so winners comfortably cover stops.",
        barPct: breadthPct,
      },
    ];

    return list;
  }, [indices, moodLabel, moodScore, movers, scan]);

  const scrollToCard = (idx: number) => {
    const track = trackRef.current;
    if (!track) return;
    const cards = track.querySelectorAll<HTMLElement>("[data-story-card]");
    const clamped = ((idx % stories.length) + stories.length) % stories.length;
    setActiveIdx(clamped);
    const target = cards[clamped];
    if (target) {
      track.scrollTo({ left: target.offsetLeft - 4, behavior: "smooth" });
    }
  };

  useEffect(() => {
    if (paused) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setActiveIdx((prev) => {
        const next = (prev + 1) % stories.length;
        const track = trackRef.current;
        const cards = track?.querySelectorAll<HTMLElement>("[data-story-card]");
        const target = cards?.[next];
        if (track && target) {
          track.scrollTo({ left: target.offsetLeft - 4, behavior: "smooth" });
        }
        return next;
      });
    }, 6000);
    return () => window.clearInterval(timer);
  }, [paused, stories.length]);

  return (
    <section
      className="space-y-3"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="ph-kicker flex items-center gap-1.5">
            <Sparkles className="h-3 w-3 text-brand" />
            Rule-based briefing · Zero AI cost
          </div>
          <h2 className="mt-0.5 text-xl font-extrabold tracking-tight text-ink-primary">
            What&apos;s happening,{" "}
            <span className="font-serif text-[1.45rem] font-normal italic text-brand">
              at a glance
            </span>
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <div className="hidden items-center gap-1 sm:flex">
            {stories.map((s, i) => (
              <button
                key={s.id}
                type="button"
                aria-label={`Go to story ${i + 1}`}
                onClick={() => scrollToCard(i)}
                className={cn(
                  "h-1.5 rounded-full transition-all",
                  i === activeIdx
                    ? "w-5 bg-brand"
                    : "w-1.5 bg-subtle hover:bg-ink-muted"
                )}
              />
            ))}
          </div>
          <button
            type="button"
            aria-label="Previous story"
            onClick={() => scrollToCard(activeIdx - 1)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-subtle bg-surface text-ink-secondary transition hover:border-brand/50 hover:text-brand"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            aria-label="Next story"
            onClick={() => scrollToCard(activeIdx + 1)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-subtle bg-surface text-ink-secondary transition hover:border-brand/50 hover:text-brand"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div ref={trackRef} className="vtl-stories-track">
        {stories.map((story) => {
          const toneBadge =
            story.tone === "bull"
              ? "bg-emerald-500/15 text-bull border-emerald-500/30"
              : story.tone === "bear"
                ? "bg-rose-500/15 text-bear border-rose-500/30"
                : "bg-amber-500/15 text-warn border-amber-500/30";
          const barColor =
            story.tone === "bull"
              ? "bg-emerald-500"
              : story.tone === "bear"
                ? "bg-rose-500"
                : "bg-amber-500";
          const clickable = Boolean(story.symbol && onSelectSymbol);

          return (
            <article
              key={story.id}
              data-story-card
              onClick={() =>
                clickable && story.symbol && onSelectSymbol?.(story.symbol, story.exchange ?? "NSE")
              }
              className={cn(
                "vtl-story-card ph-card ph-card-hover flex min-h-[192px] flex-col justify-between",
                clickable && "cursor-pointer"
              )}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] font-bold tracking-wider text-ink-muted">
                    {story.kicker}
                  </span>
                  <span
                    className={cn(
                      "rounded-full border px-2 py-0.5 text-[10px] font-bold",
                      toneBadge
                    )}
                  >
                    {story.pill}
                  </span>
                </div>
                <h3 className="mt-2.5 text-sm font-extrabold leading-snug tracking-tight text-ink-primary">
                  {story.title}
                </h3>
                <div className="mt-3 flex items-baseline justify-between gap-2">
                  <span className="font-mono text-2xl font-extrabold text-ink-primary">
                    {story.metric}
                  </span>
                  <span className="truncate text-[10px] font-medium text-ink-muted">
                    {story.sub}
                  </span>
                </div>
                {story.barPct !== undefined && (
                  <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div
                      className={cn("h-full rounded-full transition-all duration-500", barColor)}
                      style={{ width: `${Math.max(4, Math.min(100, story.barPct))}%` }}
                    />
                  </div>
                )}
              </div>

              <p className="mt-3 border-t border-subtle/80 pt-2.5 text-[11px] leading-relaxed text-ink-secondary">
                <span className="font-bold text-ink-primary">Read: </span>
                {story.read}
              </p>
            </article>
          );
        })}
      </div>
    </section>
  );
}
