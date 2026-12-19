"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ExternalLink,
  Loader2,
  Minus,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { HelpTip } from "@/components/HelpTip";
import { SkeletonBlock } from "@/components/Skeleton";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDateTimeIST, formatINR, formatPct, toNum } from "@/lib/format";
import {
  compactNumberINR,
  confidenceLabel,
  factorBarWidth,
  formatEntryZone,
  formatOptionalNumber,
  formatOptionalPct,
  scoreTone,
  verdictLabel,
  verdictTone,
  type ScoreTone,
} from "@/lib/stockAnalysis";
import type {
  AnalysisVerdict,
  Exchange,
  FactorScore,
  FundamentalsSnapshot,
  HorizonSuggestion,
  StockAnalysisResponse,
} from "@/types/api";

const VERDICT_BADGE_CLASS: Record<AnalysisVerdict, string> = {
  FAVORABLE: "border-emerald-500/40 bg-emerald-500/15 text-bull",
  WAIT: "border-amber-500/40 bg-amber-500/15 text-warn",
  NOT_FAVORABLE: "border-rose-500/40 bg-rose-500/15 text-bear",
};

const TONE_TEXT: Record<ScoreTone, string> = {
  bull: "text-bull",
  warn: "text-warn",
  bear: "text-bear",
  neutral: "text-ink-muted",
};

const TONE_BAR: Record<ScoreTone, string> = {
  bull: "bg-emerald-500",
  warn: "bg-amber-500",
  bear: "bg-rose-500",
  neutral: "bg-slate-400",
};

function VerdictBadge({ verdict }: { verdict: AnalysisVerdict }) {
  const Icon =
    verdict === "FAVORABLE"
      ? TrendingUp
      : verdict === "NOT_FAVORABLE"
        ? TrendingDown
        : Minus;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider",
        VERDICT_BADGE_CLASS[verdict]
      )}
    >
      <Icon className="h-3 w-3" />
      {verdictLabel(verdict)}
    </span>
  );
}

export function HorizonCard({
  suggestion,
  icon,
  iconTone,
}: {
  suggestion: HorizonSuggestion;
  icon: React.ReactNode;
  iconTone: ScoreTone;
}) {
  const tone = verdictTone(suggestion.verdict);
  const scoreWidth = factorBarWidth(suggestion.score);
  return (
    <div className="rounded-lg border border-subtle bg-elevated/40 p-3.5 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className={cn("rounded-md border border-subtle bg-canvas p-1.5", TONE_TEXT[iconTone])}>
            {icon}
          </span>
          <div>
            <div className="text-xs font-bold text-ink-primary">
              {suggestion.horizon_label}
            </div>
            <div className="text-[10px] text-ink-muted">
              Reference levels · not a guarantee
            </div>
          </div>
        </div>
        <VerdictBadge verdict={suggestion.verdict} />
      </div>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <div className="flex items-center justify-between text-[10px] text-ink-muted">
            <span>Composite score</span>
            <span className={cn("font-mono font-bold text-xs", TONE_TEXT[tone])}>
              {toNum(suggestion.score).toFixed(0)}/100
            </span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-canvas">
            <div
              className={cn("h-2 rounded-full", TONE_BAR[tone])}
              style={{ width: `${scoreWidth}%` }}
            />
          </div>
        </div>
        <div>
          <div className="flex items-center justify-between text-[10px] text-ink-muted">
            <span>Confidence</span>
            <span className="font-mono font-bold text-xs text-ink-primary">
              {suggestion.confidence}% · {confidenceLabel(suggestion.confidence)}
            </span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-canvas">
            <div
              className="h-2 rounded-full bg-brand"
              style={{ width: `${Math.max(0, Math.min(100, suggestion.confidence))}%` }}
            />
          </div>
        </div>
      </div>

      <p className="text-[11px] leading-relaxed text-ink-secondary">
        {suggestion.summary}
      </p>

      {suggestion.llm_summary && (
        <div className="rounded border border-brand/30 bg-brand/5 p-2.5 text-[11px] leading-relaxed text-ink-secondary">
          <div className="mb-1 flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-brand">
            <Sparkles className="h-3 w-3" /> AI narrative (grounded in computed numbers)
          </div>
          <p className="whitespace-pre-wrap">{suggestion.llm_summary}</p>
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
        <LevelCell
          label="Entry zone"
          value={formatEntryZone(suggestion.entry_low, suggestion.entry_high)}
          hint={`Risk ${toNum(suggestion.risk_pct).toFixed(1)}%`}
        />
        <LevelCell
          label="Stop-loss"
          value={formatINR(suggestion.stop_loss)}
          hint={`-${toNum(suggestion.risk_pct).toFixed(1)}% from mid`}
          tone="bear"
        />
        <LevelCell
          label="Target 1"
          value={formatINR(suggestion.target_1)}
          hint={`+${toNum(suggestion.reward_pct).toFixed(1)}%`}
          tone="bull"
        />
        <LevelCell
          label="Target 2"
          value={formatINR(suggestion.target_2)}
          hint="Extended target"
        />
        <LevelCell
          label="Risk : Reward"
          value={`1 : ${toNum(suggestion.risk_reward).toFixed(2)}`}
          hint="At Target 1"
        />
        <LevelCell
          label="Verdict"
          value={suggestion.favorable_to_buy ? "Buy bias" : "No buy bias"}
          hint={suggestion.favorable_to_buy ? "Favorable setup" : "Wait / avoid"}
          tone={tone}
        />
      </div>

      <div className="grid grid-cols-1 gap-3 border-t border-subtle pt-3 sm:grid-cols-2">
        <div>
          <div className="mb-1 flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-bull">
            <CheckCircle2 className="h-3 w-3" /> Reasons
          </div>
          {suggestion.reasons.length > 0 ? (
            <ul className="list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-ink-secondary">
              {suggestion.reasons.map((reason, idx) => (
                <li key={idx}>{reason}</li>
              ))}
            </ul>
          ) : (
            <p className="text-[11px] text-ink-muted">No positive factors triggered.</p>
          )}
        </div>
        <div>
          <div className="mb-1 flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-warn">
            <AlertTriangle className="h-3 w-3" /> Risks
          </div>
          {suggestion.risks.length > 0 ? (
            <ul className="list-disc space-y-1 pl-4 text-[11px] leading-relaxed text-ink-secondary">
              {suggestion.risks.map((risk, idx) => (
                <li key={idx}>{risk}</li>
              ))}
            </ul>
          ) : (
            <p className="text-[11px] text-ink-muted">No major risk flag triggered.</p>
          )}
        </div>
      </div>
    </div>
  );
}

function LevelCell({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: ScoreTone;
}) {
  return (
    <div className="rounded border border-subtle bg-canvas px-2.5 py-1.5">
      <div className="text-[9px] uppercase tracking-wider text-ink-muted">{label}</div>
      <div className={cn("num-mono text-xs font-bold", TONE_TEXT[tone])}>{value}</div>
      {hint && <div className="text-[9px] text-ink-muted">{hint}</div>}
    </div>
  );
}

function FactorCard({ factor }: { factor: FactorScore }) {
  const tone = scoreTone(factor.score);
  const width = factorBarWidth(factor.score);
  const shownMetrics = factor.metrics.slice(0, 5);
  return (
    <div className="rounded-lg border border-subtle bg-elevated/40 p-3 space-y-2">
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11px] font-semibold text-ink-primary">{factor.label}</div>
        {factor.available && factor.score !== null ? (
          <span className={cn("num-mono text-xs font-bold", TONE_TEXT[tone])}>
            {toNum(factor.score).toFixed(0)}
          </span>
        ) : (
          <span className="rounded border border-subtle px-1.5 py-0.5 text-[9px] font-medium text-ink-muted">
            Unavailable
          </span>
        )}
      </div>
      <div className="h-1.5 rounded-full bg-canvas">
        {factor.available && (
          <div
            className={cn("h-1.5 rounded-full", TONE_BAR[tone])}
            style={{ width: `${width}%` }}
          />
        )}
      </div>
      <div className="text-[10px] font-medium text-ink-secondary">
        {factor.label_text}
      </div>
      <p className="text-[10px] leading-snug text-ink-muted">{factor.detail}</p>
      {shownMetrics.length > 0 && (
        <ul className="space-y-0.5 border-t border-subtle pt-1.5 text-[10px] leading-snug text-ink-secondary">
          {shownMetrics.map((metric, idx) => (
            <li key={idx} className="break-words">
              · {metric}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function FundamentalsGrid({
  fundamentals,
}: {
  fundamentals: FundamentalsSnapshot;
}) {
  if (!fundamentals.available) {
    return (
      <div className="rounded-lg border border-dashed border-subtle p-3 text-[11px] text-ink-muted">
        Fundamentals unavailable from Yahoo Finance right now
        {fundamentals.error ? ` (${fundamentals.error})` : ""}. Fundamental score is
        excluded and confidence is reduced — nothing is guessed.
      </div>
    );
  }
  const rec = fundamentals.recommendation_key
    ? fundamentals.recommendation_key.replace(/_/g, " ")
    : "—";
  const metrics: Array<{ label: string; value: string }> = [
    { label: "Market cap", value: compactNumberINR(fundamentals.market_cap) },
    { label: "P/E (trailing)", value: formatOptionalNumber(fundamentals.trailing_pe) },
    { label: "P/E (forward)", value: formatOptionalNumber(fundamentals.forward_pe) },
    { label: "P/B", value: formatOptionalNumber(fundamentals.price_to_book) },
    { label: "ROE", value: formatOptionalPct(fundamentals.roe_pct, false) },
    { label: "Profit margin", value: formatOptionalPct(fundamentals.profit_margin_pct, false) },
    { label: "Revenue growth", value: formatOptionalPct(fundamentals.revenue_growth_pct) },
    { label: "Earnings growth", value: formatOptionalPct(fundamentals.earnings_growth_pct) },
    { label: "Debt / Equity", value: formatOptionalNumber(fundamentals.debt_to_equity, "%") },
    { label: "Dividend yield", value: formatOptionalPct(fundamentals.dividend_yield_pct, false) },
    { label: "Mean analyst target", value: fundamentals.target_mean_price !== null && fundamentals.target_mean_price !== undefined ? formatINR(fundamentals.target_mean_price) : "—" },
    { label: "Analyst view", value: `${rec}${fundamentals.analyst_count ? ` (${fundamentals.analyst_count})` : ""}` },
  ];
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {metrics.map((item) => (
          <div key={item.label} className="rounded border border-subtle bg-elevated/40 px-2.5 py-1.5">
            <div className="text-[9px] uppercase tracking-wider text-ink-muted">
              {item.label}
            </div>
            <div className="num-mono text-[11px] font-semibold text-ink-primary break-words">
              {item.value}
            </div>
          </div>
        ))}
      </div>
      {fundamentals.business_summary && (
        <p className="text-[10px] leading-snug text-ink-muted">
          {fundamentals.business_summary}
        </p>
      )}
    </div>
  );
}

function sentimentChipClass(label: string): string {
  const upper = label.toUpperCase();
  if (upper === "BULLISH") return "border-emerald-500/40 bg-emerald-500/10 text-bull";
  if (upper === "BEARISH") return "border-rose-500/40 bg-rose-500/10 text-bear";
  return "border-subtle bg-canvas text-ink-muted";
}

export function StockAIReport({
  symbol,
  exchange,
}: {
  symbol: string;
  exchange: Exchange;
}) {
  const [report, setReport] = useState<StockAnalysisResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const loadSeqRef = useRef(0);

  useEffect(() => {
    // Switching stock/exchange invalidates any in-flight response.
    loadSeqRef.current += 1;
    setReport(null);
    setError(null);
    setLoading(false);
  }, [symbol, exchange]);

  const runAnalysis = useCallback(
    async (refresh = false) => {
      const seq = ++loadSeqRef.current;
      setLoading(true);
      setError(null);
      try {
        const data = await quantApi.analyzeStock({ symbol, exchange, refresh });
        if (seq !== loadSeqRef.current) return;
        setReport(data);
      } catch (err) {
        if (seq !== loadSeqRef.current) return;
        setError(err);
        setReport(null);
      } finally {
        if (seq === loadSeqRef.current) setLoading(false);
      }
    },
    [symbol, exchange]
  );

  const changeVal = report ? toNum(report.change_pct) : 0;

  return (
    <div className="panel p-3.5 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle pb-2.5">
        <div className="flex items-start gap-2">
          <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
          <div>
            <h2 className="flex items-center gap-1.5 text-sm font-bold text-ink-primary">
              AI Stock Analyst — Swing &amp; Positional
              <HelpTip topic="ai_analyst_panel" />
            </h2>
            <p className="text-[11px] text-ink-muted">
              Daily chart technicals, Yahoo fundamentals, news &amp; mood → two
              buy / not-buy suggestions for {symbol}. No intraday calls.
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {report && (
            <button
              type="button"
              onClick={() => void runAnalysis(true)}
              disabled={loading}
              className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-medium text-ink-secondary hover:border-brand/50 hover:text-brand disabled:opacity-50"
              title="Re-run with fresh fundamentals and news"
            >
              <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
              Refresh data
            </button>
          )}
          <button
            type="button"
            onClick={() => void runAnalysis(false)}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded bg-brand px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:opacity-90 disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {loading
              ? "Analysing…"
              : report
                ? "Re-run analysis"
                : "Run AI Analysis"}
          </button>
          <HelpTip topic="ai_analyst_run" />
        </div>
      </div>

      {loading && !report && (
        <div className="space-y-2.5">
          <p className="text-[11px] text-ink-muted">
            Fetching daily candles, Yahoo Finance fundamentals and news headlines.
            This can take 5–15 seconds on the first run.
          </p>
          <SkeletonBlock className="h-12 w-full" />
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <SkeletonBlock className="h-64 w-full" />
            <SkeletonBlock className="h-64 w-full" />
          </div>
        </div>
      )}

      <ErrorBanner error={error} onRetry={() => void runAnalysis(false)} />

      {!report && !loading && !error && (
        <div className="rounded-lg border border-dashed border-subtle bg-elevated/30 p-4 text-[11px] leading-relaxed text-ink-muted">
          Click <span className="font-semibold text-ink-secondary">Run AI Analysis</span>{" "}
          to score {symbol} on technicals, fundamentals, news/internet mood and stock
          mood. You will get two separate suggestions:{" "}
          <span className="text-ink-secondary">Swing (3–15 trading days)</span> and{" "}
          <span className="text-ink-secondary">Positional (3–12 months)</span>, each
          with buy / wait / avoid verdict, confidence, entry zone, stop-loss, targets
          and risk-reward. Research only — not investment advice.
        </div>
      )}

      {report && (
        <div className="space-y-4">
          {/* Report header */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-subtle bg-elevated/40 px-3 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-bold text-ink-primary">
                {report.symbol}
              </span>
              <span className="rounded border border-subtle bg-canvas px-1.5 py-0.5 text-[10px] text-ink-secondary">
                {report.exchange}
              </span>
              <span className="text-[11px] text-ink-secondary">{report.company_name}</span>
              {report.sector && (
                <span className="rounded bg-brand/10 px-1.5 py-0.5 text-[10px] text-brand">
                  {report.sector}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <span className="num-mono font-bold text-ink-primary">
                {formatINR(report.last_price)}
              </span>
              {report.change_pct !== null && report.change_pct !== undefined && (
                <span
                  className={cn(
                    "num-mono font-semibold",
                    changeVal >= 0 ? "text-bull" : "text-bear"
                  )}
                >
                  {formatPct(report.change_pct)}
                </span>
              )}
              <span
                className={cn(
                  "rounded border px-1.5 py-0.5 font-mono text-[9px] font-semibold uppercase",
                  report.analysis_mode === "GEMINI_GROUNDED"
                    ? "border-purple-500/40 bg-purple-500/10 text-purple-700 dark:text-purple-300"
                    : "border-subtle bg-canvas text-ink-muted"
                )}
                title={
                  report.analysis_mode === "GEMINI_GROUNDED"
                    ? "Narratives polished by Gemini from verified numbers; scores and levels are deterministic"
                    : "Deterministic rule engine (no LLM key configured)"
                }
              >
                {report.analysis_mode === "GEMINI_GROUNDED"
                  ? "Gemini grounded narrative"
                  : "Deterministic engine"}
              </span>
              <span className="inline-flex items-center gap-1 text-[10px] text-ink-muted">
                Generated {formatDateTimeIST(report.generated_at)}
                <HelpTip topic="ai_analysis_mode" />
              </span>
            </div>
          </div>

          {/* Two suggestions */}
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <HorizonCard
              suggestion={report.swing}
              icon={<TrendingUp className="h-4 w-4" />}
              iconTone="bull"
            />
            <HorizonCard
              suggestion={report.positional}
              icon={<BarChart3 className="h-4 w-4" />}
              iconTone="warn"
            />
          </div>

          {/* Factor breakdown */}
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Factor Scores (0–100)
              <HelpTip topic="ai_mood_proxies" />
              <HelpTip topic="ai_verdict_scale" />
            </div>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
              {report.factors.map((factor) => (
                <FactorCard key={factor.key} factor={factor} />
              ))}
            </div>
          </div>

          {/* News & sentiment */}
          <div className="rounded-lg border border-subtle bg-elevated/30 p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-1.5">
              <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
                News &amp; Headline Sentiment
                <HelpTip topic="ai_news_sentiment" />
              </div>
              <span className="text-[10px] text-ink-muted">{report.news_summary}</span>
            </div>
            {report.news.length === 0 ? (
              <p className="text-[11px] text-ink-muted">
                No recent headlines found from Yahoo Finance or Google News.
              </p>
            ) : (
              <ul className="divide-y divide-subtle/70">
                {report.news.slice(0, 8).map((item, idx) => {
                  const safeUrl =
                    item.url.startsWith("https://") || item.url.startsWith("http://")
                      ? item.url
                      : "";
                  return (
                    <li key={idx} className="flex items-start gap-2 py-1.5 text-[11px]">
                      <span
                        className={cn(
                          "mt-0.5 shrink-0 rounded border px-1.5 py-0.5 font-mono text-[9px] font-semibold",
                          sentimentChipClass(item.sentiment_label)
                        )}
                      >
                        {item.sentiment_label}
                      </span>
                      <div className="min-w-0 flex-1">
                        {safeUrl ? (
                          <a
                            href={safeUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-start gap-1 font-medium text-ink-primary hover:text-brand hover:underline"
                          >
                            <span>{item.title}</span>
                            <ExternalLink className="mt-0.5 h-2.5 w-2.5 shrink-0" />
                          </a>
                        ) : (
                          <span className="font-medium text-ink-primary">{item.title}</span>
                        )}
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-ink-muted">
                          {item.publisher && <span>{item.publisher}</span>}
                          {item.published_at && (
                            <span>· {formatDateTimeIST(item.published_at, { dateOnly: true })}</span>
                          )}
                          {item.high_severity_negative && (
                            <span className="font-semibold text-bear">· severe risk keyword</span>
                          )}
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          {/* Fundamentals */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-ink-muted">
              Fundamentals Snapshot (Yahoo Finance)
              <HelpTip topic="ai_fundamentals" />
            </div>
            <FundamentalsGrid fundamentals={report.fundamentals} />
          </div>

          {/* Sources & disclaimer */}
          <div className="rounded-lg border border-subtle bg-elevated/30 p-3 space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-[10px] text-ink-muted">
              <span className="font-semibold uppercase tracking-wider">Sources</span>
              {report.sources.map((src, idx) => (
                <span
                  key={idx}
                  className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-1.5 py-0.5"
                  title={src.detail}
                >
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      src.status === "OK" ? "bg-emerald-500" : "bg-rose-500"
                    )}
                  />
                  {src.name}
                </span>
              ))}
            </div>
            <div className="flex items-start gap-2 rounded border border-amber-500/30 bg-amber-500/5 p-2.5 text-[10px] leading-relaxed text-ink-secondary">
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" />
              <span>{report.disclaimer}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
