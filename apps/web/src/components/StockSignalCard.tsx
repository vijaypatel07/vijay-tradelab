"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  Info,
  Minus,
  RefreshCw,
  Scale,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { SkeletonBlock } from "@/components/Skeleton";
import { ApiError, quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  formatDateTimeIST,
  formatINR,
  formatNumber,
  toNum,
} from "@/lib/format";
import type {
  BacktestHeadline,
  ContextSourceStatus,
  Exchange,
  MentionMetricsSchema,
  SignalChecklistItem,
  SignalContext,
  SignalMode,
  SignalResponse,
  SignalStatus,
} from "@/types/api";

const INDEX_SYMBOLS = new Set([
  "NIFTY",
  "NIFTY50",
  "NIFTY 50",
  "BANKNIFTY",
  "SENSEX",
  "NIFTY_FIN_SERVICE",
  "NSEI",
  "NSEBANK",
  "BSESN",
  "CNXIT",
]);

export function isIndexSymbol(symbol: string): boolean {
  const clean = String(symbol || "")
    .trim()
    .toUpperCase()
    .replace(/\.(NS|BO)$/i, "");
  return clean.startsWith("^") || INDEX_SYMBOLS.has(clean);
}

export function safeHttpUrl(value: string | null | undefined): string | null {
  const raw = String(value || "").trim();
  if (!raw || raw.length > 1000) return null;
  const lower = raw.toLowerCase();
  if (lower.startsWith("http://") || lower.startsWith("https://")) {
    return raw;
  }
  return null;
}

const STATUS_BADGE: Record<SignalStatus, string> = {
  BUY: "border-emerald-500/40 bg-emerald-500/15 text-bull",
  WAIT: "border-amber-500/40 bg-amber-500/15 text-warn",
  AVOID: "border-rose-500/40 bg-rose-500/15 text-bear",
};

const CATEGORY_ORDER = [
  "trend",
  "strength",
  "setup",
  "regime",
  "plan",
  "results",
  "quality",
  "data",
];

const CATEGORY_LABEL: Record<string, string> = {
  trend: "Trend",
  strength: "Relative strength",
  setup: "Setup & trigger",
  regime: "Market regime",
  plan: "Trade plan validity",
  results: "Results blackout",
  quality: "Quality checks (confidence only)",
  data: "Data completeness (confidence only)",
};

function StatusBadge({ status }: { status: SignalStatus }) {
  const Icon =
    status === "BUY" ? TrendingUp : status === "AVOID" ? TrendingDown : Minus;
  return (
    <span
      data-testid="signal-status-badge"
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-bold uppercase tracking-wider",
        STATUS_BADGE[status]
      )}
    >
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {status}
    </span>
  );
}

function MetaItem({
  label,
  value,
}: {
  label: string;
  value: React.ReactNode;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] uppercase tracking-wide text-ink-muted">{label}</dt>
      <dd className="mt-0.5 truncate text-[11px] font-medium text-ink-primary">{value}</dd>
    </div>
  );
}

export function RegimeBanner({ regime }: { regime: SignalResponse["regime"] }) {
  const niftyTxt =
    regime.nifty_close != null && regime.nifty_sma != null
      ? `${formatNumber(regime.nifty_close, 2)} vs ${regime.nifty_ma_length}-DMA ${formatNumber(
          regime.nifty_sma,
          2
        )}`
      : "Nifty data insufficient";
  const breadthTxt =
    regime.breadth_available && regime.breadth_pct != null
      ? `${formatNumber(regime.breadth_pct, 1)}% vs min ${formatNumber(
          regime.breadth_min_pct,
          1
        )}%`
      : "Breadth unavailable (Nifty rule only)";
  return (
    <section
      data-testid="regime-banner"
      className={cn(
        "rounded-lg border p-3 text-xs",
        regime.allow_new_buy
          ? "border-emerald-500/30 bg-emerald-500/5"
          : "border-amber-500/40 bg-amber-500/5"
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold text-ink-primary">
          {regime.allow_new_buy ? (
            <CheckCircle2 className="h-4 w-4 text-bull" aria-hidden="true" />
          ) : (
            <ShieldAlert className="h-4 w-4 text-warn" aria-hidden="true" />
          )}
          <span>
            Market regime: new BUY {regime.allow_new_buy ? "allowed" : "blocked"}
          </span>
        </div>
        {regime.as_of && (
          <span className="text-[10px] text-ink-muted">
            As of {regime.as_of}
          </span>
        )}
      </div>
      <div className="mt-2 grid grid-cols-1 gap-1.5 text-[11px] text-ink-secondary sm:grid-cols-2">
        <div>
          <span className="text-ink-muted">Nifty: </span>
          <span className="num-mono">{niftyTxt}</span>
        </div>
        <div>
          <span className="text-ink-muted">
            Breadth ({regime.breadth_ma_length}-DMA):{" "}
          </span>
          <span className="num-mono">{breadthTxt}</span>
        </div>
      </div>
      {regime.explanation && (
        <p className="mt-1.5 text-[11px] text-ink-muted">{regime.explanation}</p>
      )}
      {regime.flags.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-1">
          {regime.flags.map((flag) => (
            <span
              key={flag}
              className="rounded border border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-ink-muted"
            >
              {flag}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}

export function TradePlanCard({ data }: { data: SignalResponse }) {
  const plan = data.plan;
  if (!plan) return null;
  const mode = data.mode;
  const setupLabel =
    plan.setup === "A"
      ? mode === "swing"
        ? "Setup A — pullback"
        : "Setup A — pullback / reversal"
      : plan.setup === "B"
        ? "Setup B — breakout"
        : plan.setup || "Rule setup";
  return (
    <section
      data-testid="trade-plan"
      className="rounded-lg border border-brand/40 bg-elevated/50 p-3.5 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Scale className="h-4 w-4 text-brand" aria-hidden="true" />
          <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
            Trade plan
          </h3>
        </div>
        <span className="rounded border border-subtle bg-canvas px-2 py-0.5 text-[10px] font-medium text-ink-secondary">
          {setupLabel}
        </span>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4">
        <MetaItem label="Entry (next-open reference)" value={<span className="num-mono text-sm font-bold text-ink-primary">{formatINR(plan.entry)}</span>} />
        <MetaItem label="Stop-loss" value={<span className="num-mono text-sm font-bold text-bear">{formatINR(plan.stop_loss)}</span>} />
        <MetaItem label="Target 1" value={<span className="num-mono text-sm font-bold text-bull">{formatINR(plan.target_1)}</span>} />
        <MetaItem label="Target 2" value={<span className="num-mono text-sm font-bold text-bull">{formatINR(plan.target_2)}</span>} />
        <MetaItem label="Quantity" value={<span className="num-mono">{plan.quantity.toLocaleString("en-IN")} shares</span>} />
        <MetaItem label="Risk per share" value={<span className="num-mono">{formatINR(plan.risk_per_share)}</span>} />
        <MetaItem label="Risk amount" value={<span className="num-mono">{formatINR(plan.risk_amount)}</span>} />
        <MetaItem label="Position value" value={<span className="num-mono">{formatINR(plan.position_value)}</span>} />
        <MetaItem label="Reward:risk T1" value={<span className="num-mono">1 : {toNum(plan.reward_risk_t1).toFixed(2)}</span>} />
        <MetaItem label="Reward:risk T2" value={<span className="num-mono">1 : {toNum(plan.reward_risk_t2).toFixed(2)}</span>} />
        <MetaItem label="ATR (signal day)" value={<span className="num-mono">{formatINR(plan.atr)}</span>} />
        <MetaItem label="Sizing cap" value={<span className="font-mono text-[10px]">{plan.binding_cap}</span>} />
        {plan.resistance != null && (
          <MetaItem label="Resistance cap" value={<span className="num-mono">{formatINR(plan.resistance)}</span>} />
        )}
        <MetaItem label="Capital basis" value={<span className="num-mono">{formatINR(plan.capital)}</span>} />
      </dl>
      <div className="space-y-1 rounded-md border border-subtle bg-canvas/60 p-2.5 text-[11px] text-ink-secondary">
        <p>
          <span className="font-semibold text-ink-primary">Entry note: </span>
          Entry is a next-open reference computed from the completed signal-day close.
          Orders placed after the close fill at the next session open; if the next open
          invalidates the trigger or plan, the trade is skipped. No guaranteed fills.
        </p>
        <p>
          <span className="font-semibold text-ink-primary">Exit plan: </span>
          {mode === "swing"
            ? "Book 50% at Target 1 and move the stop to entry. Time-stop: exit any remaining position at the close of holding day 10 (entry session counts as day 1)."
            : "Book 50% at Target 1; the initial stop remains. Exit the remainder at Target 2 if touched, otherwise trail out on the first completed weekly close below the 10-week EMA or the 3× weekly ATR chandelier, filled at the next session open. Target 2 or trail, whichever comes first."}
        </p>
      </div>
    </section>
  );
}

function ChecklistRow({ item }: { item: SignalChecklistItem }) {
  return (
    <li
      data-testid={`checklist-${item.key}`}
      className="flex items-start gap-2 rounded-md border border-subtle/70 bg-canvas/40 px-2.5 py-2"
    >
      {item.passed ? (
        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bull" aria-hidden="true" />
      ) : (
        <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bear" aria-hidden="true" />
      )}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span
            className={cn(
              "rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide",
              item.passed
                ? "bg-emerald-500/15 text-bull"
                : "bg-rose-500/15 text-bear"
            )}
          >
            {item.passed ? "Pass" : "Fail"}
          </span>
          <span className="text-[11px] font-semibold text-ink-primary">
            {item.label}
          </span>
          <span
            className={cn(
              "rounded border px-1 py-0.5 text-[9px] uppercase",
              item.mandatory
                ? "border-subtle text-ink-secondary"
                : "border-sky-500/30 text-sky-500 dark:text-sky-300"
            )}
          >
            {item.mandatory ? "Mandatory" : "Quality / data"}
          </span>
          <span className="font-mono text-[9px] text-ink-muted">
            wt {formatNumber(item.weight, 2)}
          </span>
        </div>
        {item.detail && (
          <p className="mt-1 text-[11px] leading-relaxed text-ink-secondary">
            {item.detail}
          </p>
        )}
      </div>
    </li>
  );
}

export function ChecklistSection({
  passed,
  failed,
}: {
  passed: SignalChecklistItem[];
  failed: SignalChecklistItem[];
}) {
  const groups = useMemo(() => {
    const all = [...passed, ...failed];
    const map = new Map<string, SignalChecklistItem[]>();
    for (const item of all) {
      const cat = item.category || "other";
      if (!map.has(cat)) map.set(cat, []);
      map.get(cat)!.push(item);
    }
    const order = [
      ...CATEGORY_ORDER.filter((c) => map.has(c)),
      ...[...map.keys()].filter((c) => !CATEGORY_ORDER.includes(c)),
    ];
    return order.map((cat) => ({
      category: cat,
      label: CATEGORY_LABEL[cat] || cat.replace(/_/g, " "),
      items: map.get(cat)!,
    }));
  }, [passed, failed]);

  return (
    <section data-testid="signal-checklist" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
          Rule checklist
        </h3>
        <span className="text-[10px] text-ink-muted">
          {passed.length} passed · {failed.length} failed (mandatory checks gate BUY)
        </span>
      </div>
      {groups.map((group) => (
        <div key={group.category} className="space-y-1.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            {group.label}
          </div>
          <ul className="space-y-1.5">
            {group.items.map((item) => (
              <ChecklistRow key={item.key} item={item} />
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

function headlineRow(
  label: string,
  block: BacktestHeadline,
  highlight = false
): React.ReactNode {
  return (
    <tr key={label} className={highlight ? "bg-elevated/50" : undefined}>
      <td className="whitespace-nowrap px-2 py-1.5 font-medium text-ink-primary">{label}</td>
      <td className="num-mono px-2 py-1.5 text-right">{block.trade_count}</td>
      <td className="num-mono px-2 py-1.5 text-right">{formatNumber(block.win_rate_pct, 1)}%</td>
      <td className="num-mono px-2 py-1.5 text-right">{formatNumber(block.avg_r, 3)}</td>
      <td className="num-mono px-2 py-1.5 text-right">
        {block.profit_factor != null ? formatNumber(block.profit_factor, 2) : "N/A"}
      </td>
      <td className="num-mono px-2 py-1.5 text-right">{formatNumber(block.max_drawdown_r, 2)}</td>
    </tr>
  );
}

export function BacktestStatsSection({ data }: { data: SignalResponse }) {
  const stats = data.backtest_stats;
  return (
    <section
      data-testid="backtest-stats"
      className="rounded-lg border border-subtle bg-elevated/30 p-3.5 space-y-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
          Backtest research · {data.mode === "swing" ? "Swing" : "Positional"}
        </h3>
        {stats && (
          <span
            data-testid="backtest-sample-size"
            className="rounded border border-subtle bg-canvas px-2 py-0.5 font-mono text-[10px] text-ink-secondary"
          >
            Sample size: {stats.sample_size} trades
          </span>
        )}
      </div>
      {!stats ? (
        <p className="text-[11px] text-ink-muted">
          No backtest report available for this mode yet. Treat rule confidence as an
          uncalibrated checklist score.
        </p>
      ) : (
        <>
          <p className="text-[11px] text-ink-muted">
            {stats.period.start} to {stats.period.end} · 70/30 split at{" "}
            <span className="font-mono">{stats.period.split_date}</span> · net of modeled
            costs · historical research only, not a promise of future returns.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] border-collapse text-[11px]">
              <thead>
                <tr className="border-b border-subtle text-left text-[10px] uppercase tracking-wide text-ink-muted">
                  <th className="px-2 py-1.5">Period</th>
                  <th className="px-2 py-1.5 text-right">Trades</th>
                  <th className="px-2 py-1.5 text-right">Win rate</th>
                  <th className="px-2 py-1.5 text-right">Avg R</th>
                  <th className="px-2 py-1.5 text-right">PF</th>
                  <th className="px-2 py-1.5 text-right">Max DD (R)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-subtle/60">
                {headlineRow("All", stats.all, true)}
                {headlineRow("In-sample", stats.in_sample)}
                {headlineRow("Out-of-sample", stats.out_of_sample)}
              </tbody>
            </table>
          </div>
          <details className="text-[11px] text-ink-secondary">
            <summary className="cursor-pointer font-medium text-ink-primary">
              Methodology &amp; caveats
            </summary>
            <ul className="mt-1.5 list-disc space-y-1 pl-4">
              {stats.caveats.map((caveat, idx) => (
                <li key={idx}>{caveat}</li>
              ))}
              <li>
                Overlapping trades across symbols are allowed and sized from fixed capital
                without compounding; max drawdown is on the cumulative net-R trade
                sequence, not a capital-feasible portfolio drawdown.
              </li>
            </ul>
          </details>
        </>
      )}
    </section>
  );
}

function sourceIsOk(source: ContextSourceStatus): boolean {
  return String(source.status || "").toUpperCase() === "OK";
}

function contextSourceDetail(source: ContextSourceStatus): string {
  const status = String(source.status || "").toUpperCase();
  const detail = String(source.detail || "").trim();
  if (status === "OK") return detail || "Available";
  if (status === "DISABLED") {
    return detail ? `No data — disabled (${detail})` : "No data — disabled";
  }
  return detail ? `No data — ${detail}` : "No data";
}

function collectContextSources(context: SignalContext): ContextSourceStatus[] {
  const seen = new Set<string>();
  const out: ContextSourceStatus[] = [];
  for (const src of [
    ...(context.sources || []),
    ...(context.news?.sources || []),
    ...(context.institutions?.sources || []),
    ...(context.social?.sources || []),
  ]) {
    if (!src || !src.name) continue;
    const key = `${src.name}|${src.status}|${src.detail}|${src.as_of || ""}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(src);
  }
  return out;
}

function MentionSummary({
  label,
  metrics,
}: {
  label: string;
  metrics: MentionMetricsSchema | null | undefined;
}) {
  if (!metrics) {
    return (
      <div className="text-[11px] text-ink-muted">
        <span className="font-semibold text-ink-secondary">{label}: </span>
        No data
      </div>
    );
  }
  return (
    <div className="text-[11px] text-ink-secondary">
      <span className="font-semibold text-ink-primary">{label}: </span>
      {metrics.spike ? "spike flagged" : "no spike"}
      {metrics.latest_date ? ` · latest completed ${metrics.latest_date}` : ""}
      {metrics.latest_value != null ? ` · value ${formatNumber(metrics.latest_value, 2)}` : ""}
      {metrics.baseline_mean != null
        ? ` · baseline ${formatNumber(metrics.baseline_mean, 2)} (${metrics.samples} days)`
        : ""}
      {metrics.cadence_limited ? " · cadence limited" : ""}
      {metrics.negative_spike ? " · negative buzz" : ""}
    </div>
  );
}

export function ContextSection({ context }: { context: SignalContext }) {
  const sources = useMemo(() => collectContextSources(context), [context]);
  const decision = context.decision;
  const newsItems = context.news?.items || [];
  const rules = context.rules?.length ? context.rules : decision.rules || [];
  const contextFlags = Array.from(
    new Set([...(context.flags || []), ...(decision.flags || [])])
  );
  return (
    <section
      data-testid="signal-context"
      className="rounded-lg border border-subtle bg-elevated/20 p-3.5 space-y-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
          Context filter (downgrade-only)
        </h3>
        <span className="rounded border border-subtle bg-canvas px-2 py-0.5 text-[10px] text-ink-secondary">
          {context.enabled ? "Enabled" : "Disabled"}
        </span>
      </div>
      <p className="text-[11px] text-ink-secondary" data-testid="context-decision">
        Core <span className="font-bold">{decision.core_status}</span> → final{" "}
        <span className="font-bold">{decision.final_status}</span>
        {decision.downgraded ? " (downgraded)" : " (unchanged)"}. Context can only keep
        or lower the core status; it never creates or upgrades a BUY.
      </p>
      {(decision.downgrade_reason || context.downgrade_reason) && (
        <div
          data-testid="context-downgrade-reason"
          className="flex items-start gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-2.5 text-[11px] text-ink-secondary"
        >
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />
          <div>
            <span className="font-semibold text-ink-primary">
              Downgrade / veto reason:{" "}
            </span>
            {decision.downgrade_reason || context.downgrade_reason}
          </div>
        </div>
      )}
      {rules.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Triggered context rules
          </div>
          <ul className="space-y-1.5">
            {rules.map((rule, idx) => (
              <li
                key={`${rule.rule_id}-${idx}`}
                className="rounded-md border border-subtle bg-canvas/40 p-2 text-[11px]"
              >
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={cn(
                      "rounded px-1.5 py-0.5 text-[9px] font-bold uppercase",
                      rule.action === "AVOID"
                        ? "bg-rose-500/15 text-bear"
                        : "bg-amber-500/15 text-warn"
                    )}
                  >
                    {rule.action}
                  </span>
                  <span className="font-mono text-[10px] text-ink-muted">
                    {rule.rule_id}
                  </span>
                  {rule.source && (
                    <span className="text-[10px] text-ink-muted">· {rule.source}</span>
                  )}
                </div>
                <p className="mt-1 text-ink-secondary">{rule.reason}</p>
                {rule.detail && (
                  <p className="mt-0.5 text-[10px] text-ink-muted">{rule.detail}</p>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
          Context flags
        </div>
        {contextFlags.length === 0 ? (
          <p className="mt-1 text-[11px] text-ink-muted">None</p>
        ) : (
          <div className="mt-1 flex flex-wrap gap-1">
            {contextFlags.map((flag) => (
              <span
                key={flag}
                className="rounded border border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-ink-muted"
              >
                {flag}
              </span>
            ))}
          </div>
        )}
      </div>
      <div className="space-y-1.5">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
          Context sources
        </div>
        {sources.length === 0 ? (
          <p className="text-[11px] text-ink-muted">No data — no context sources reported.</p>
        ) : (
          <ul className="space-y-1.5">
            {sources.map((source, idx) => {
              const ok = sourceIsOk(source);
              const href = safeHttpUrl(source.url || undefined);
              return (
                <li
                  key={`${source.name}-${idx}`}
                  data-testid="context-source"
                  className="flex flex-wrap items-start justify-between gap-2 rounded-md border border-subtle bg-canvas/40 px-2.5 py-1.5 text-[11px]"
                >
                  <div className="min-w-0 flex-1">
                    <span className="font-medium text-ink-primary">{source.name}</span>
                    <span
                      className={cn(
                        "ml-2 rounded px-1 py-0.5 text-[9px] font-bold uppercase",
                        ok
                          ? "bg-emerald-500/15 text-bull"
                          : "bg-slate-500/15 text-ink-muted"
                      )}
                    >
                      {ok ? "OK" : source.status}
                    </span>
                    {source.as_of && (
                      <span className="ml-2 text-[10px] text-ink-muted">
                        as of {source.as_of}
                      </span>
                    )}
                    <p
                      className={cn(
                        "mt-0.5 text-[10px]",
                        ok ? "text-ink-secondary" : "text-amber-600 dark:text-warn"
                      )}
                    >
                      {contextSourceDetail(source)}
                    </p>
                    {href && (
                      <a
                        href={href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-0.5 inline-flex items-center gap-1 text-[10px] text-brand underline"
                      >
                        Source link <ExternalLink className="h-2.5 w-2.5" />
                      </a>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div className="rounded-md border border-subtle bg-canvas/40 p-2.5 space-y-1 text-[11px] text-ink-secondary">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Institutions
          </div>
          <div>
            Status: {context.institutions.enabled ? context.institutions.status : "Disabled"}
            {context.institutions.as_of ? ` · as of ${context.institutions.as_of}` : ""}
          </div>
          {context.institutions.shareholding_lag_days != null && (
            <div>Shareholding data lag: {context.institutions.shareholding_lag_days} days</div>
          )}
          {context.institutions.delivery_latest_pct != null && (
            <div>
              Delivery: {formatNumber(context.institutions.delivery_latest_pct, 2)}%
              {context.institutions.delivery_avg_pct != null
                ? ` vs avg ${formatNumber(context.institutions.delivery_avg_pct, 2)}%`
                : ""}
            </div>
          )}
        </div>
        <div className="rounded-md border border-subtle bg-canvas/40 p-2.5 space-y-1 text-[11px] text-ink-secondary">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Social attention
          </div>
          <div>
            Status: {context.social.enabled ? context.social.status : "Disabled"} · spike:{" "}
            {context.social.spike ? "yes" : "no"} · euphoria:{" "}
            {context.social.euphoria ? "yes" : "no"}
          </div>
          {context.social.euphoria_detail && (
            <div className="text-[10px] text-ink-muted">{context.social.euphoria_detail}</div>
          )}
          <MentionSummary label="Google Trends" metrics={context.social.trends} />
          <MentionSummary label="Reddit" metrics={context.social.reddit} />
        </div>
      </div>
      <div className="space-y-1.5">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
          News &amp; events
        </div>
        <div className="text-[11px] text-ink-muted">
          Status: {context.news.enabled ? context.news.status : "Disabled"}
          {context.news.severe_count > 0
            ? ` · ${context.news.severe_count} severe negative item(s)`
            : ""}
        </div>
        {newsItems.length === 0 ? (
          <p className="text-[11px] text-ink-muted">No data — no recent news items.</p>
        ) : (
          <ul className="space-y-1.5">
            {newsItems.map((item, idx) => {
              const href = safeHttpUrl(item.url);
              return (
                <li
                  key={`${item.title}-${idx}`}
                  data-testid="context-news-item"
                  className="rounded-md border border-subtle bg-canvas/40 p-2.5 text-[11px]"
                >
                  <div className="flex flex-wrap items-start gap-1.5">
                    {href ? (
                      <a
                        href={href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 font-semibold text-ink-primary underline decoration-brand/40 hover:text-brand"
                      >
                        {item.title} <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                    ) : (
                      <span className="font-semibold text-ink-primary">{item.title}</span>
                    )}
                    {item.severe && (
                      <span className="rounded bg-rose-500/15 px-1.5 py-0.5 text-[9px] font-bold uppercase text-bear">
                        Severe
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] text-ink-muted">
                    <span>{item.event_type}</span>
                    <span>{item.direction}</span>
                    <span>{item.severity}</span>
                    <span>{item.source}</span>
                    {item.published_at && (
                      <span className="inline-flex items-center gap-1">
                        <Clock className="h-2.5 w-2.5" />
                        {formatDateTimeIST(item.published_at)}
                      </span>
                    )}
                  </div>
                  {item.summary && (
                    <p className="mt-1 text-ink-secondary">{item.summary}</p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

function CardSkeleton() {
  return (
    <div data-testid="signal-loading" className="panel p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <SkeletonBlock className="h-4 w-56" />
        <SkeletonBlock className="h-6 w-24" />
      </div>
      <SkeletonBlock className="h-16 w-full" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <SkeletonBlock className="h-24 w-full" />
        <SkeletonBlock className="h-24 w-full" />
      </div>
      <SkeletonBlock className="h-4 w-40" />
    </div>
  );
}

export function StockSignalCard({
  symbol,
  exchange,
}: {
  symbol: string;
  exchange: Exchange;
}) {
  const [mode, setMode] = useState<SignalMode>("swing");
  const [data, setData] = useState<SignalResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [refreshTick, setRefreshTick] = useState(0);
  const refreshRequestedRef = useRef(false);
  const cacheRef = useRef<Record<string, SignalResponse>>({});
  const abortRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(0);

  const hidden = isIndexSymbol(symbol);
  const normalizedSymbol = String(symbol || "").trim().toUpperCase();
  const cacheKey = `${normalizedSymbol}|${exchange}|${mode}`;

  useEffect(() => {
    if (hidden) {
      abortRef.current?.abort();
      setData(null);
      setError(null);
      setLoading(false);
      return;
    }
    const forceRefresh = refreshRequestedRef.current;
    refreshRequestedRef.current = false;
    if (forceRefresh) {
      delete cacheRef.current[cacheKey];
    }
    const cached = cacheRef.current[cacheKey];
    if (cached && !forceRefresh) {
      abortRef.current?.abort();
      setData(cached);
      setError(null);
      setLoading(false);
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const requestId = ++requestIdRef.current;
    setData(null);
    setError(null);
    setLoading(true);

    quantApi
      .getSignal(normalizedSymbol, mode, {
        exchange,
        refresh: forceRefresh,
        signal: controller.signal,
      })
      .then((response) => {
        if (requestId !== requestIdRef.current || controller.signal.aborted) return;
        cacheRef.current[cacheKey] = response;
        setData(response);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (
          controller.signal.aborted ||
          requestId !== requestIdRef.current ||
          (err && typeof err === "object" && (err as { name?: string }).name === "AbortError")
        ) {
          return;
        }
        setData(null);
        setError(err);
        setLoading(false);
      });

    return () => {
      controller.abort();
    };
    // cacheKey captures symbol/exchange/mode; refreshTick triggers explicit refetch.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cacheKey, exchange, mode, normalizedSymbol, refreshTick, hidden]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const handleRefresh = useCallback(() => {
    refreshRequestedRef.current = true;
    setRefreshTick((n) => n + 1);
  }, []);

  if (hidden) return null;
  if (error instanceof ApiError && error.code === "INDEX_NOT_SUPPORTED") return null;

  return (
    <section
      data-testid="stock-signal-card"
      aria-label={`${normalizedSymbol} swing and positional signals`}
      className="panel p-4 space-y-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-sm font-bold text-ink-primary">
              Swing &amp; Positional Signals
            </h2>
            <span className="rounded border border-subtle bg-elevated px-2 py-0.5 font-mono text-[10px] text-ink-secondary">
              {normalizedSymbol} · {exchange}
            </span>
          </div>
          <p className="mt-1 text-[11px] text-ink-muted">
            Deterministic price, volume, relative-strength and regime rules. No LLM makes
            the BUY / WAIT / AVOID decision.
          </p>
        </div>
        <button
          type="button"
          onClick={handleRefresh}
          disabled={loading}
          aria-label="Refresh signal"
          className="inline-flex items-center gap-1.5 rounded-md border border-subtle bg-elevated px-2.5 py-1.5 text-[11px] font-medium text-ink-primary hover:border-brand/50 disabled:opacity-50"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", loading && "animate-spin")} />
          Refresh
        </button>
      </div>

      <div role="tablist" aria-label="Signal horizon" className="flex flex-wrap gap-1 rounded-lg border border-subtle bg-canvas/50 p-1">
        {(
          [
            { id: "swing" as const, label: "Swing", hint: "2–15 sessions" },
            { id: "positional" as const, label: "Positional", hint: "weeks–months" },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`signal-tab-${tab.id}`}
            aria-selected={mode === tab.id}
            aria-controls={`signal-panel-${tab.id}`}
            onClick={() => setMode(tab.id)}
            className={cn(
              "flex-1 rounded-md px-3 py-1.5 text-left text-[11px] font-semibold transition-colors",
              mode === tab.id
                ? "bg-elevated text-ink-primary shadow-terminal"
                : "text-ink-muted hover:text-ink-primary"
            )}
          >
            {tab.label}
            <span className="ml-1.5 text-[10px] font-normal text-ink-muted">
              {tab.hint}
            </span>
          </button>
        ))}
      </div>

      <div
        id={`signal-panel-${mode}`}
        role="tabpanel"
        aria-labelledby={`signal-tab-${mode}`}
        className="space-y-4"
      >
        {loading && !data && <CardSkeleton />}

        {!loading && error != null && !data && (
          <ErrorBanner error={error} onRetry={handleRefresh} />
        )}

        {data && (
          <>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={data.status} />
                  <span className="text-xs font-semibold text-ink-primary">
                    {data.company_name}
                  </span>
                  {data.setup && (
                    <span className="rounded border border-subtle bg-elevated px-1.5 py-0.5 text-[10px] text-ink-secondary">
                      Setup {data.setup}
                    </span>
                  )}
                </div>
                <p className="max-w-3xl text-xs text-ink-secondary" data-testid="signal-summary">
                  {data.summary}
                </p>
              </div>
              <div
                data-testid="signal-confidence"
                className="w-full rounded-lg border border-subtle bg-elevated/50 p-2.5 sm:w-64"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-ink-primary">
                    Rule confidence
                  </span>
                  <span className="num-mono text-sm font-bold text-ink-primary">
                    {data.confidence}%
                  </span>
                </div>
                <div className="mt-1.5 h-1.5 rounded-full bg-canvas">
                  <div
                    className="h-1.5 rounded-full bg-brand"
                    style={{ width: `${Math.max(0, Math.min(100, data.confidence))}%` }}
                  />
                </div>
                <p className="mt-1.5 text-[10px] leading-snug text-ink-muted">
                  Rule confidence (deterministic, not calibrated)
                </p>
              </div>
            </div>

            {loading && (
              <div className="flex items-center gap-1.5 text-[10px] text-ink-muted">
                <RefreshCw className="h-3 w-3 animate-spin" /> Refreshing signal…
              </div>
            )}

            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-md border border-subtle bg-canvas/40 p-2.5 sm:grid-cols-4">
              <MetaItem
                label="Data timestamp (IST)"
                value={formatDateTimeIST(data.data_timestamp)}
              />
              <MetaItem
                label={`Reference close (${data.price_basis})`}
                value={
                  data.reference_close != null
                    ? formatINR(data.reference_close)
                    : "N/A"
                }
              />
              <MetaItem label="Data source" value={data.data_source} />
              <MetaItem
                label="Weekly completed through"
                value={data.weekly_completed_through || "N/A"}
              />
            </dl>

            {data.flags.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5" data-testid="signal-flags">
                <span className="text-[10px] font-semibold uppercase tracking-wide text-ink-muted">
                  Flags
                </span>
                {data.flags.map((flag) => (
                  <span
                    key={flag}
                    className={cn(
                      "rounded border px-1.5 py-0.5 font-mono text-[10px]",
                      flag === "price_scale_mismatch"
                        ? "border-amber-500/40 bg-amber-500/10 text-warn"
                        : "border-subtle bg-elevated text-ink-muted"
                    )}
                  >
                    {flag}
                  </span>
                ))}
              </div>
            )}

            {data.flags.includes("price_scale_mismatch") && (
              <div
                data-testid="price-scale-warning"
                className="flex items-start gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-2.5 text-[11px] text-ink-secondary"
              >
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" />
                <div>
                  <span className="font-semibold text-ink-primary">
                    Price scale warning:{" "}
                  </span>
                  Signal levels use split/dividend-adjusted data whose reference close
                  differs materially from the live chart quote. Expect small differences
                  around corporate actions or data timing.
                </div>
              </div>
            )}

            {data.status === "BUY" && !data.plan && (
              <div
                data-testid="missing-plan-error"
                role="alert"
                className="flex items-start gap-2 rounded-md border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11px] text-ink-secondary"
              >
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-bear" />
                <div>
                  <span className="font-semibold text-ink-primary">
                    Invalid BUY response:{" "}
                  </span>
                  the server returned BUY without a valid trade plan. Price levels are
                  hidden until a valid plan is available.
                </div>
              </div>
            )}

            <RegimeBanner regime={data.regime} />

            {data.status === "BUY" && data.plan && <TradePlanCard data={data} />}

            <ChecklistSection
              passed={data.reasons_passed}
              failed={data.reasons_failed}
            />

            <BacktestStatsSection data={data} />

            <ContextSection context={data.context} />

            <div className="flex flex-wrap items-start gap-2 rounded-md border border-subtle bg-canvas/40 p-2.5 text-[10px] text-ink-muted">
              <Info className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
              <span data-testid="signal-disclaimer">{data.disclaimer}</span>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
