"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  BarChart3,
  Bot,
  Download,
  Printer,
  Send,
  Sparkles,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { HelpTip } from "@/components/HelpTip";
import { EquityCurveChart } from "@/components/LightweightChart";
import { useWorkspace } from "@/context/WorkspaceContext";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  downloadCSV,
  formatINR,
  formatPct,
  formatSignedINR,
  toNum,
} from "@/lib/format";
import type {
  AIAssistantQueryResponse,
  PortfolioAnalyticsResponse,
} from "@/types/api";

const SUGGESTED_QUESTIONS = [
  "What behavioral mistake is costing me the most P&L?",
  "Summarize my win rate, profit factor, and consecutive loss risk.",
  "Which strategy or symbol is driving my realized edge?",
];

export default function AnalyticsAIPage() {
  const { activePortfolioId, activePortfolio } = useWorkspace();

  const [analytics, setAnalytics] = useState<PortfolioAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [aiError, setAiError] = useState<unknown>(null);
  const [aiHistory, setAiHistory] = useState<
    Array<{ q: string; res: AIAssistantQueryResponse }>
  >([]);

  const loadAnalytics = useCallback(async () => {
    if (!activePortfolioId) {
      setAnalytics(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await quantApi.getAnalytics(activePortfolioId);
      setAnalytics(data);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, [activePortfolioId]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics]);

  async function handleAskAI(promptText?: string) {
    const q = (promptText ?? question).trim();
    if (!activePortfolioId || q.length < 3) return;
    setAsking(true);
    setAiError(null);
    try {
      const res = await quantApi.queryAIAssistant({
        portfolio_id: activePortfolioId,
        question: q,
      });
      setAiHistory((prev) => [{ q, res }, ...prev]);
      if (!promptText) setQuestion("");
    } catch (err) {
      setAiError(err);
    } finally {
      setAsking(false);
    }
  }

  function handleExportCsv() {
    if (!analytics) return;
    const m = analytics.metrics;
    downloadCSV(
      `vijay-tradelab-analytics-${activePortfolio?.name ?? "portfolio"}.csv`,
      ["Metric", "Value"],
      [
        ["Total Trades", m.total_trades],
        ["Winning Trades", m.winning_trades],
        ["Losing Trades", m.losing_trades],
        ["Win Rate %", m.win_rate_pct],
        ["Profit Factor", m.profit_factor ?? "Infinity"],
        ["Expectancy (INR)", m.expectancy],
        ["Sharpe Ratio", m.sharpe_ratio],
        ["Sortino Ratio", m.sortino_ratio],
        ["Max Drawdown %", m.max_drawdown_pct],
        ["Max Drawdown (INR)", m.max_drawdown_inr],
        ["Net Return %", m.net_return_pct],
        ["Final Equity (INR)", m.final_equity],
        ["Total Costs (INR)", m.total_costs],
        ["Max Consecutive Losses", analytics.max_consecutive_losses],
      ]
    );
  }

  if (!activePortfolioId) {
    return (
      <div className="panel space-y-2 p-8 text-center">
        <h1 className="text-base font-bold text-ink-primary">
          Quant Performance Analytics
        </h1>
        <p className="text-xs text-ink-muted">
          Select or create a virtual portfolio to inspect Quant Analytics and grounded
          AI research insights.
        </p>
      </div>
    );
  }

  const m = analytics?.metrics;
  const sectorEntries = Object.entries(analytics?.sector_exposure ?? {}).sort(
    (a, b) => toNum(b[1]) - toNum(a[1])
  );
  const sectorCapPct = toNum(activePortfolio?.max_sector_exposure_pct, 35);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <BarChart3 className="h-4 w-4 text-brand" />
            Quant Performance Analytics, Risk Engine & Grounded AI
          </h1>
          <p className="text-[11px] text-ink-muted">
            Institutional edge metrics, sector concentration guard, behavioral mistake cost
            & read-only DB-grounded insights
          </p>
        </div>

        <div className="no-print flex items-center gap-2">
          <button
            type="button"
            onClick={handleExportCsv}
            disabled={!analytics}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium hover:border-brand/50 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </button>
          <HelpTip topic="analytics_export_csv" />
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded border border-subtle bg-elevated px-3 py-1.5 text-xs font-medium hover:border-brand/50"
          >
            <Printer className="h-3.5 w-3.5" />
            Print Tear Sheet
          </button>
          <HelpTip topic="analytics_print_tear_sheet" />
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadAnalytics} />

      {loading && !analytics ? (
        <div className="panel p-10 text-center text-xs text-ink-muted">
          Computing portfolio performance statistics...
        </div>
      ) : (
        m && (
          <>
            {/* Quant Metrics Grid */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
              <div className="panel p-3">
                <div className="flex items-center text-[10px] text-ink-muted">
                  Profit Factor <ExplainBadge topic="profit_factor" />
                </div>
                <div className="num-mono mt-1 text-base font-bold text-brand">
                  {m.profit_factor ? toNum(m.profit_factor).toFixed(2) : "∞"}
                </div>
                <div className="num-mono text-[10px] text-ink-muted">
                  Win Rate {toNum(m.win_rate_pct).toFixed(1)}% ({m.total_trades} trades)
                </div>
              </div>

              <div className="panel p-3">
                <div className="flex items-center text-[10px] text-ink-muted">
                  Expectancy <ExplainBadge topic="expectancy" />
                </div>
                <div
                  className={cn(
                    "num-mono mt-1 text-base font-bold",
                    toNum(m.expectancy) >= 0 ? "text-bull" : "text-bear"
                  )}
                >
                  {formatSignedINR(m.expectancy)}
                </div>
                <div className="num-mono text-[10px] text-ink-muted">
                  Avg W: {formatINR(m.avg_win)}
                </div>
              </div>

              <div className="panel p-3">
                <div className="flex items-center text-[10px] text-ink-muted">
                  Sharpe Ratio <ExplainBadge topic="sharpe" />
                </div>
                <div className="num-mono mt-1 text-base font-bold">
                  {toNum(m.sharpe_ratio).toFixed(2)}
                </div>
                <div className="num-mono text-[10px] text-ink-muted">
                  Net Ret: {formatPct(m.net_return_pct)}
                </div>
              </div>

              <div className="panel p-3">
                <div className="flex items-center text-[10px] text-ink-muted">
                  Sortino Ratio <ExplainBadge topic="sortino" />
                </div>
                <div className="num-mono mt-1 text-base font-bold">
                  {toNum(m.sortino_ratio).toFixed(2)}
                </div>
                <div className="num-mono text-[10px] text-ink-muted">
                  Avg L: {formatINR(m.avg_loss)}
                </div>
              </div>

              <div className="panel p-3">
                <div className="flex items-center text-[10px] text-ink-muted">
                  Max Drawdown <ExplainBadge topic="max_drawdown" />
                </div>
                <div className="num-mono mt-1 text-base font-bold text-bear">
                  -{toNum(m.max_drawdown_pct).toFixed(2)}%
                </div>
                <div className="num-mono text-[10px] text-ink-muted">
                  {formatINR(m.max_drawdown_inr)}
                </div>
              </div>

              <div className="panel p-3">
                <div className="flex items-center text-[10px] text-ink-muted">
                  Loss Streak / Fees <HelpTip topic="analytics_loss_streak_fees" />
                </div>
                <div className="num-mono mt-1 text-base font-bold text-warn">
                  {analytics.consecutive_losses} / {analytics.max_consecutive_losses}
                </div>
                <div className="num-mono text-[10px] text-ink-muted">
                  Costs: {formatINR(m.total_costs)}
                </div>
              </div>
            </div>

            {/* Equity Curve & Sector Exposure */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
              <div className="panel p-3.5 lg:col-span-7">
                <h2 className="mb-2 flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                  Portfolio Equity Progression
                  <HelpTip topic="analytics_equity_curve" />
                </h2>
                <EquityCurveChart
                  points={analytics.equity_curve}
                  primaryLabel={activePortfolio?.name ?? "Portfolio"}
                  height={250}
                />
              </div>

              <div className="panel p-3.5 lg:col-span-5">
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                    Sector Concentration Guard
                    <HelpTip topic="analytics_sector_guard" />
                  </h2>
                  <span className="font-mono text-[10px] text-ink-muted">
                    Cap: {sectorCapPct.toFixed(0)}%
                  </span>
                </div>

                {sectorEntries.length === 0 ? (
                  <div className="py-12 text-center text-xs text-ink-muted">
                    No active sector exposure (100% virtual cash).
                  </div>
                ) : (
                  <div className="space-y-3">
                    {sectorEntries.map(([sector, pctRaw]) => {
                      const pct = toNum(pctRaw);
                      const breached = pct > sectorCapPct;
                      return (
                        <div key={sector} className="space-y-1 text-xs">
                          <div className="flex justify-between">
                            <span className="font-medium text-ink-primary">
                              {sector}
                            </span>
                            <span
                              className={cn(
                                "num-mono font-semibold",
                                breached ? "text-warn" : "text-ink-secondary"
                              )}
                            >
                              {pct.toFixed(1)}% {breached ? "(Over Cap)" : ""}
                            </span>
                          </div>
                          <div className="h-2 w-full overflow-hidden rounded-full bg-elevated">
                            <div
                              className={cn(
                                "h-full rounded-full",
                                breached ? "bg-amber-400" : "bg-brand"
                              )}
                              style={{ width: `${Math.min(100, Math.max(2, pct))}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Strategy Attribution & Mistake Cost Breakdown */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="panel p-3.5">
                <h2 className="mb-2.5 flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                  Strategy Attribution
                  <HelpTip topic="analytics_strategy_attribution" />
                </h2>
                {analytics.strategy_attribution.length === 0 ? (
                  <div className="py-6 text-center text-xs text-ink-muted">
                    Tag trades with Strategy Playbooks on the Desk or Journal to track
                    attribution.
                  </div>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                        <th className="py-1.5 pr-2">Strategy</th>
                        <th className="py-1.5 px-2 text-right">Trades</th>
                        <th className="py-1.5 px-2 text-right">Win %</th>
                        <th className="py-1.5 pl-2 text-right">Net P&L</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/60">
                      {analytics.strategy_attribution.map((row, idx) => {
                        const name = String(
                          row.strategy_name ?? row.strategy ?? "Discretionary"
                        );
                        const trades = Number(row.trades ?? row.count ?? 0);
                        const winRate = toNum(
                          row.win_rate_pct as number | string | undefined
                        );
                        const netPnl = toNum(
                          (row.net_pnl ?? row.total_net_pnl) as
                            | number
                            | string
                            | undefined
                        );
                        return (
                          <tr key={`${name}-${idx}`}>
                            <td className="py-2 pr-2 font-medium">{name}</td>
                            <td className="num-mono py-2 px-2 text-right">{trades}</td>
                            <td className="num-mono py-2 px-2 text-right">
                              {winRate.toFixed(1)}%
                            </td>
                            <td
                              className={cn(
                                "num-mono py-2 pl-2 text-right font-semibold",
                                netPnl >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatSignedINR(netPnl)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>

              <div className="panel p-3.5">
                <h2 className="mb-2.5 flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                  Behavioral Mistake Cost Breakdown
                  <HelpTip topic="analytics_mistake_cost" />
                </h2>
                {analytics.mistake_cost_breakdown.length === 0 ? (
                  <div className="py-6 text-center text-xs text-ink-muted">
                    No mistake tags logged yet. Use Journal Reflections to quantify
                    emotional leaks.
                  </div>
                ) : (
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                        <th className="py-1.5 pr-2">Mistake / Tag</th>
                        <th className="py-1.5 px-2 text-right">Occurrences</th>
                        <th className="py-1.5 pl-2 text-right">P&L Impact</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/60">
                      {analytics.mistake_cost_breakdown.map((row, idx) => {
                        const tag = String(row.mistake_tag ?? row.tag ?? "Untagged");
                        const count = Number(row.occurrences ?? row.count ?? 0);
                        const pnl = toNum(
                          (row.net_pnl ?? row.total_net_pnl ?? row.cost_inr) as
                            | number
                            | string
                            | undefined
                        );
                        return (
                          <tr key={`${tag}-${idx}`}>
                            <td className="py-2 pr-2 font-medium">{tag}</td>
                            <td className="num-mono py-2 px-2 text-right">{count}</td>
                            <td
                              className={cn(
                                "num-mono py-2 pl-2 text-right font-semibold",
                                pnl >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatSignedINR(pnl)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                )}
              </div>
            </div>

            {/* Stock-Wise & Day-of-Week Breakdowns */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="panel p-3.5">
                <h2 className="mb-2.5 flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                  Stock-Wise Attribution
                  <HelpTip topic="analytics_stock_attribution" />
                </h2>
                {!analytics.stock_attribution || analytics.stock_attribution.length === 0 ? (
                  <div className="py-6 text-center text-xs text-ink-muted">
                    Closed SELL executions will populate per-stock P&amp;L and win rates here.
                  </div>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                          <th className="py-1.5 pr-2">Stock</th>
                          <th className="py-1.5 px-2 text-right">Exits</th>
                          <th className="py-1.5 px-2 text-right">Win %</th>
                          <th className="py-1.5 pl-2 text-right">Net P&amp;L</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-subtle/60">
                        {analytics.stock_attribution.map((row) => (
                          <tr key={row.symbol}>
                            <td className="py-2 pr-2">
                              <span className="font-mono font-bold text-ink-primary">{row.symbol}</span>
                              <div className="text-[10px] text-ink-muted">{row.company_name}</div>
                            </td>
                            <td className="num-mono py-2 px-2 text-right">{row.trades}</td>
                            <td className="num-mono py-2 px-2 text-right">
                              {toNum(row.win_rate_pct).toFixed(1)}%
                            </td>
                            <td
                              className={cn(
                                "num-mono py-2 pl-2 text-right font-semibold",
                                row.net_pnl >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatSignedINR(row.net_pnl)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div className="panel p-3.5">
                <h2 className="mb-2.5 flex items-center gap-1 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                  Day-of-Week Exit Performance (IST)
                  <HelpTip topic="analytics_weekday_attribution" />
                </h2>
                {!analytics.day_of_week_attribution ||
                analytics.day_of_week_attribution.length === 0 ? (
                  <div className="py-6 text-center text-xs text-ink-muted">
                    Weekday P&amp;L patterns appear once SELL exits are closed.
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {analytics.day_of_week_attribution.map((row) => (
                      <div
                        key={row.day}
                        className="flex items-center justify-between rounded border border-subtle bg-elevated/40 px-3 py-2 text-xs"
                      >
                        <div>
                          <span className="font-mono font-bold text-ink-primary">{row.day}</span>
                          <span className="ml-2 text-[10px] text-ink-muted">
                            {row.trades} exits · {toNum(row.win_rate_pct).toFixed(0)}% win
                          </span>
                        </div>
                        <span
                          className={cn(
                            "num-mono font-semibold",
                            row.net_pnl >= 0 ? "text-bull" : "text-bear"
                          )}
                        >
                          {formatSignedINR(row.net_pnl)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Grounded Read-Only AI Research Assistant */}
            <div className="panel p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-subtle pb-2.5">
                <div className="flex items-center gap-2">
                  <Bot className="h-4 w-4 text-brand" />
                  <h2 className="text-xs font-bold uppercase tracking-wider text-ink-primary">
                    Read-Only Grounded AI Research Assistant
                  </h2>
                  <ExplainBadge topic="grounded_ai" />
                </div>
                <span className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-bull">
                  DB-GROUNDED · CITES REAL IDS · ZERO ADVICE
                </span>
              </div>

              {analytics.ai_insights.length > 0 && (
                <div className="rounded-lg border border-subtle bg-elevated/50 p-3 text-xs">
                  <div className="mb-1.5 flex items-center gap-1.5 font-semibold text-brand">
                    <Sparkles className="h-3.5 w-3.5" />
                    Automated Portfolio Diagnostics
                    <HelpTip topic="analytics_diagnostics" />
                  </div>
                  <ul className="list-disc space-y-1 pl-5 text-ink-secondary">
                    {analytics.ai_insights.map((line, i) => (
                      <li key={i}>{line}</li>
                    ))}
                  </ul>
                </div>
              )}

              <div className="no-print flex flex-wrap items-center gap-1.5">
                <span className="inline-flex items-center gap-1 text-[10px] text-ink-muted">
                  Suggested
                  <HelpTip topic="analytics_ai_prompts" />
                </span>
                {SUGGESTED_QUESTIONS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => void handleAskAI(q)}
                    disabled={asking}
                    className="rounded-full border border-subtle bg-elevated px-2.5 py-1 text-[11px] text-ink-secondary hover:border-brand/50 hover:text-brand"
                  >
                    {q}
                  </button>
                ))}
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void handleAskAI();
                }}
                className="no-print flex gap-2"
              >
                <input
                  type="text"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Ask about your real trades, mistake costs, or backtest robustness..."
                  className="input-terminal flex-1 px-3 py-2"
                  minLength={3}
                  maxLength={500}
                />
                <button
                  type="submit"
                  disabled={asking || question.trim().length < 3}
                  className="inline-flex items-center gap-1.5 rounded bg-brand px-4 py-2 text-xs font-semibold text-slate-950 disabled:opacity-50"
                >
                  <Send className="h-3.5 w-3.5" />
                  {asking ? "Analyzing..." : "Ask"}
                </button>
                <HelpTip topic="analytics_ai_ask" />
              </form>

              <ErrorBanner error={aiError} />

              {aiHistory.length > 0 && (
                <div className="space-y-3 pt-1">
                  {aiHistory.map((item, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-subtle bg-elevated/40 p-3 text-xs space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-ink-primary">
                          Q: {item.q}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="rounded bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-brand">
                            {item.res.grounded_mode}
                          </span>
                          <HelpTip topic="analytics_grounded_mode" />
                        </span>
                      </div>
                      <pre className="whitespace-pre-wrap font-sans leading-relaxed text-ink-secondary">
                        {item.res.answer_markdown}
                      </pre>
                      {(item.res.cited_order_ids.length > 0 ||
                        item.res.cited_journal_ids.length > 0) && (
                        <div className="flex flex-wrap items-center gap-1.5 border-t border-subtle pt-2 text-[10px] font-mono text-ink-muted">
                          <span>Citations:</span>
                          {item.res.cited_order_ids.map((id) => (
                            <span
                              key={`o-${id}`}
                              className="rounded border border-subtle bg-canvas px-1.5 py-0.5"
                            >
                              order:{id.slice(0, 8)}
                            </span>
                          ))}
                          {item.res.cited_journal_ids.map((id) => (
                            <span
                              key={`j-${id}`}
                              className="rounded border border-subtle bg-canvas px-1.5 py-0.5"
                            >
                              journal:{id.slice(0, 8)}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )
      )}
    </div>
  );
}
