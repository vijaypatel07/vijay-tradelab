"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ExternalLink, Loader2, Newspaper, RefreshCw, Search } from "lucide-react";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { MarketNewsResponse } from "@/types/api";

const PRESET_TOPICS = [
  { label: "NIFTY 500", q: "" },
  { label: "Results & Earnings", q: "quarterly results earnings" },
  { label: "RBI & Macro", q: "RBI repo rate inflation India" },
  { label: "Breakouts", q: "NSE breakout rally" },
];

function relTime(iso: string | null): string {
  if (!iso) return "";
  const ms = Date.now() - Date.parse(iso);
  if (!Number.isFinite(ms) || ms < 0) return "";
  const mins = Math.floor(ms / 60000);
  if (mins < 60) return `${Math.max(1, mins)}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export function LiveMarketNews({ limit = 10 }: { limit?: number }) {
  const [query, setQuery] = useState("");
  const [inputVal, setInputVal] = useState("");
  const [data, setData] = useState<MarketNewsResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(
    async (q: string, refresh = false) => {
      setLoading(true);
      try {
        const res = await quantApi.getMarketNews(q, limit, refresh);
        setData(res);
      } catch {
        setData({
          status: "UNAVAILABLE",
          query: q || "NIFTY 500",
          source: "Google News RSS",
          fetched_at: new Date().toISOString(),
          items: [],
          note: "News feed could not be loaded right now.",
        });
      } finally {
        setLoading(false);
      }
    },
    [limit]
  );

  useEffect(() => {
    void load(query);
  }, [query, load]);

  return (
    <section className="ph-card space-y-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Newspaper className="h-4 w-4 text-brand" />
          <h2 className="text-sm font-extrabold tracking-tight text-ink-primary">
            Market &amp; Stock News
          </h2>
          <span className="rounded-full bg-elevated px-2 py-0.5 text-[10px] font-bold text-ink-muted">
            RSS · Original Publishers
          </span>
        </div>
        <button
          type="button"
          onClick={() => void load(query, true)}
          disabled={loading}
          className="inline-flex items-center gap-1 rounded-lg border border-subtle bg-elevated px-2.5 py-1 text-[11px] font-semibold text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-50"
        >
          <RefreshCw className={cn("h-3 w-3", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setQuery(inputVal.trim());
          }}
          className="relative flex-1 min-w-[200px]"
        >
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-ink-muted" />
          <input
            type="text"
            value={inputVal}
            onChange={(e) => setInputVal(e.target.value)}
            placeholder="Search stock or topic (e.g. RELIANCE, TCS, Auto)…"
            className="input-terminal w-full py-1.5 pl-8 pr-3 text-xs"
          />
        </form>
        <div className="flex flex-wrap gap-1.5">
          {PRESET_TOPICS.map((t) => (
            <button
              key={t.label}
              type="button"
              onClick={() => {
                setInputVal(t.q);
                setQuery(t.q);
              }}
              className={cn(
                "rounded-full border px-2.5 py-1 text-[10px] font-bold transition",
                query === t.q
                  ? "border-brand bg-brand/15 text-brand"
                  : "border-subtle bg-elevated text-ink-muted hover:text-ink-primary"
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {loading && (
        <div className="flex items-center justify-center gap-2 py-8 text-xs text-ink-muted">
          <Loader2 className="h-4 w-4 animate-spin text-brand" />
          Fetching permitted news headlines…
        </div>
      )}

      {!loading && (!data || data.items.length === 0) && (
        <p className="py-6 text-center text-xs text-ink-muted">
          {data?.note || "No matching headlines available."}
        </p>
      )}

      {!loading && data && data.items.length > 0 && (
        <div className="grid gap-2 md:grid-cols-2">
          {data.items.map((item, i) => (
            <a
              key={`${item.url}-${i}`}
              href={item.url}
              target="_blank"
              rel="noopener noreferrer"
              className="group flex flex-col justify-between gap-2 rounded-xl border border-subtle bg-elevated/40 p-3 transition hover:border-brand/50 hover:bg-surface"
            >
              <div className="line-clamp-2 text-xs font-bold leading-snug text-ink-primary group-hover:text-brand">
                {item.title}
              </div>
              <div className="flex items-center justify-between gap-2 text-[10px] text-ink-muted">
                <span className="truncate font-semibold">
                  {item.publisher}
                  {relTime(item.published_at) ? ` · ${relTime(item.published_at)}` : ""}
                </span>
                <ExternalLink className="h-3 w-3 shrink-0 opacity-60 group-hover:opacity-100" />
              </div>
            </a>
          ))}
        </div>
      )}
    </section>
  );
}
