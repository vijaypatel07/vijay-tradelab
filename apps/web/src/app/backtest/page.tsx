"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Download,
  FlaskConical,
  GitCompare,
  Play,
  ShieldCheck,
} from "lucide-react";
import { ErrorBanner } from "@/components/ErrorBanner";
import { ExplainBadge } from "@/components/ExplainBadge";
import { HelpTip } from "@/components/HelpTip";
import { EquityCurveChart } from "@/components/LightweightChart";
import { quantApi } from "@/lib/api";
import { cn } from "@/lib/cn";
import {
  downloadCSV,
  formatDateTimeIST,
  formatINR,
  formatPct,
  formatSignedINR,
  toNum,
} from "@/lib/format";
import type {
  BacktestMetricsSummary,
  BacktestRunResult,
  ChargeProfile,
  Exchange,
  StrategyTemplate,
} from "@/types/api";

const TEMPLATE_INFO: Record<
  StrategyTemplate,
  { label: string; description: string }
> = {
  EMA_CROSS: {
    label: "EMA Crossover (Trend Following)",
    description:
      "Buys when Fast EMA crosses above Slow EMA; exits on reverse cross, SL, or Target.",
  },
  SMA_CROSS: {
    label: "SMA Crossover (Positional Golden Cross)",
    description:
      "Buys when Fast SMA crosses above Slow SMA for multi-month positional trends.",
  },
  RSI_MEAN_REVERSION: {
    label: "RSI Mean Reversion",
    description:
      "Buys oversold dips (RSI < oversold) and exits on RSI recovery, SL, or Target.",
  },
  MACD_TREND: {
    label: "MACD Signal Trend",
    description:
      "Enters when MACD line crosses above Signal line with momentum confirmation.",
  },
  BREAKOUT_20D: {
    label: "20-Day High Breakout",
    description:
      "Enters when Close breaks above trailing 20-bar high (evaluated strictly at t+1 Open).",
  },
  BOLLINGER_MEAN_REVERSION: {
    label: "Bollinger Bands Mean Reversion",
    description:
      "Buys dips below lower Bollinger Band (20, 2σ) and exits near upper band or SL/Target.",
  },
};

const UNIVERSE_PRESETS: Record<string, string[]> = {
  "NIFTY Core 5": ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"],
  "Banking Leaders": ["HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK"],
  "IT & Digital": ["TCS", "INFY", "WIPRO", "HCLTECH", "TECHM"],
  "Auto & Infra": ["TATAMOTORS", "MARUTI", "M&M", "LT", "BHARTIARTL"],
};

function defaultDateRange(): { start: string; end: string } {
  const end = new Date();
  const start = new Date();
  start.setFullYear(end.getFullYear() - 2);
  return {
    start: start.toISOString().slice(0, 10),
    end: end.toISOString().slice(0, 10),
  };
}

export default function BacktestLabPage() {
  const initialDates = useMemo(() => defaultDateRange(), []);

  const [runName, setRunName] = useState("NIFTY EMA Cross 1D");
  const [template, setTemplate] = useState<StrategyTemplate>("EMA_CROSS");
  const [symbolsText, setSymbolsText] = useState("RELIANCE, TCS, INFY, HDFCBANK");
  const [exchange, setExchange] = useState<Exchange>("NSE");
  const [timeframe, setTimeframe] = useState("1d");
  const [startDate, setStartDate] = useState(initialDates.start);
  const [endDate, setEndDate] = useState(initialDates.end);
  const [inSampleRatio, setInSampleRatio] = useState("0.70");
  const [initialCapital, setInitialCapital] = useState("100000");
  const [positionSizePct, setPositionSizePct] = useState("20");
  const [stopLossPct, setStopLossPct] = useState("3.0");
  const [targetPct, setTargetPct] = useState("6.0");
  const [slippageBps, setSlippageBps] = useState("5");
  const [chargeProfile, setChargeProfile] = useState<ChargeProfile>("NSE_CNC");

  // Template specific params
  const [fastEma, setFastEma] = useState("20");
  const [slowEma, setSlowEma] = useState("50");
  const [rsiOversold, setRsiOversold] = useState("35");
  const [rsiOverbought, setRsiOverbought] = useState("65");

  const [savedRuns, setSavedRuns] = useState<BacktestRunResult[]>([]);
  const [runA, setRunA] = useState<BacktestRunResult | null>(null);
  const [runB, setRunB] = useState<BacktestRunResult | null>(null);
  const [runAId, setRunAId] = useState<string>("");
  const [runBId, setRunBId] = useState<string>("");

  const [tradeSplitFilter, setTradeSplitFilter] = useState<
    "ALL" | "IN_SAMPLE" | "OUT_OF_SAMPLE"
  >("ALL");

  const [running, setRunning] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const loadSavedRuns = useCallback(async () => {
    try {
      const list = await quantApi.listBacktests();
      setSavedRuns(list);
      if (list.length > 0) {
        setRunA((prev) => prev ?? list[0]);
        setRunAId((prev) => prev || list[0].id);
      }
    } catch {
      /* non-fatal on initial boot */
    }
  }, []);

  useEffect(() => {
    void loadSavedRuns();
  }, [loadSavedRuns]);

  async function selectRunA(id: string) {
    setRunAId(id);
    if (!id) {
      setRunA(null);
      return;
    }
    try {
      const full = await quantApi.getBacktest(id);
      setRunA(full);
    } catch (err) {
      const local = savedRuns.find((r) => r.id === id) ?? null;
      if (local) setRunA(local);
      else setError(err);
    }
  }

  async function selectRunB(id: string) {
    setRunBId(id);
    if (!id) {
      setRunB(null);
      return;
    }
    try {
      const full = await quantApi.getBacktest(id);
      setRunB(full);
    } catch {
      const local = savedRuns.find((r) => r.id === id) ?? null;
      setRunB(local);
    }
  }

  async function handleRunBacktest(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const parsedSymbols = symbolsText
      .split(/[\s,]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean)
      .slice(0, 15);

    if (parsedSymbols.length === 0) {
      setError("Enter at least 1 NSE symbol.");
      return;
    }

    const posSize = Math.max(2, Math.min(100, Number(positionSizePct) || 20));
    const params: Record<string, unknown> = {};
    if (template === "EMA_CROSS") {
      params.fast_period = Number(fastEma) || 20;
      params.slow_period = Number(slowEma) || 50;
    } else if (template === "SMA_CROSS") {
      params.sma_fast_period = Number(fastEma) || 20;
      params.sma_slow_period = Number(slowEma) || 50;
    } else if (template === "RSI_MEAN_REVERSION") {
      params.oversold = Number(rsiOversold) || 35;
      params.overbought = Number(rsiOverbought) || 65;
    } else if (template === "BOLLINGER_MEAN_REVERSION") {
      params.bb_period = 20;
      params.bb_std = "2.0";
    }

    setRunning(true);
    try {
      const result = await quantApi.runBacktest({
        run_name: runName.trim() || `${template} Backtest`,
        strategy_template: template,
        symbols: parsedSymbols,
        exchange,
        timeframe,
        start_date: startDate,
        end_date: endDate,
        in_sample_ratio: Number(inSampleRatio) || 0.7,
        initial_capital: Number(initialCapital) || 100000,
        position_size_pct: posSize,
        stop_loss_pct: Number(stopLossPct) || 3.0,
        target_pct: Number(targetPct) || 6.0,
        slippage_bps: Number(slippageBps) || 5.0,
        charge_profile: chargeProfile,
        params,
      });
      setRunA(result);
      setRunAId(result.id);
      setSavedRuns((prev) => [result, ...prev.filter((r) => r.id !== result.id)]);
    } catch (err) {
      setError(err);
    } finally {
      setRunning(false);
    }
  }

  const filteredTrades = useMemo(() => {
    if (!runA) return [];
    if (tradeSplitFilter === "ALL") return runA.trades;
    return runA.trades.filter((t) => t.sample_split === tradeSplitFilter);
  }, [runA, tradeSplitFilter]);

  function handleExportTradesCsv() {
    if (!runA) return;
    downloadCSV(
      `backtest-${runA.run_name.replace(/\s+/g, "_")}-trades.csv`,
      [
        "Symbol",
        "Split",
        "Regime",
        "Entry_TS",
        "Exit_TS",
        "Qty",
        "Entry_Price",
        "Exit_Price",
        "Gross_PnL",
        "Total_Costs",
        "Net_PnL",
        "R_Multiple",
        "Exit_Reason",
      ],
      filteredTrades.map((t) => [
        t.symbol,
        t.sample_split,
        t.regime_label,
        t.entry_ts,
        t.exit_ts,
        t.quantity,
        t.entry_price,
        t.exit_price,
        t.gross_pnl,
        t.total_costs,
        t.net_pnl,
        t.r_multiple,
        t.exit_reason,
      ])
    );
  }

  function renderMetricCell(
    label: string,
    isVal: string,
    oosVal: string,
    positiveGood = true,
    rawOosNum?: number
  ) {
    return (
      <tr key={label} className="hover:bg-elevated/40">
        <td className="py-2 pr-3 font-medium text-ink-secondary">{label}</td>
        <td className="num-mono py-2 px-3 text-right text-ink-primary">{isVal}</td>
        <td
          className={cn(
            "num-mono py-2 pl-3 text-right font-semibold",
            rawOosNum === undefined
              ? "text-ink-primary"
              : positiveGood
                ? rawOosNum >= 0
                  ? "text-bull"
                  : "text-bear"
                : "text-warn"
          )}
        >
          {oosVal}
        </td>
      </tr>
    );
  }

  function buildComparisonRows(mA: BacktestMetricsSummary, mB: BacktestMetricsSummary) {
    const rows = [
      {
        label: "Net Return %",
        a: formatPct(mA.net_return_pct),
        b: formatPct(mB.net_return_pct),
        delta: `${(toNum(mA.net_return_pct) - toNum(mB.net_return_pct)).toFixed(2)}%`,
      },
      {
        label: "Total Trades",
        a: String(mA.total_trades),
        b: String(mB.total_trades),
        delta: String(mA.total_trades - mB.total_trades),
      },
      {
        label: "Win Rate %",
        a: `${toNum(mA.win_rate_pct).toFixed(1)}%`,
        b: `${toNum(mB.win_rate_pct).toFixed(1)}%`,
        delta: `${(toNum(mA.win_rate_pct) - toNum(mB.win_rate_pct)).toFixed(1)}%`,
      },
      {
        label: "Profit Factor",
        a: mA.profit_factor ? toNum(mA.profit_factor).toFixed(2) : "∞",
        b: mB.profit_factor ? toNum(mB.profit_factor).toFixed(2) : "∞",
        delta:
          mA.profit_factor && mB.profit_factor
            ? (toNum(mA.profit_factor) - toNum(mB.profit_factor)).toFixed(2)
            : "—",
      },
      {
        label: "Sharpe Ratio",
        a: toNum(mA.sharpe_ratio).toFixed(2),
        b: toNum(mB.sharpe_ratio).toFixed(2),
        delta: (toNum(mA.sharpe_ratio) - toNum(mB.sharpe_ratio)).toFixed(2),
      },
      {
        label: "Max Drawdown %",
        a: `${toNum(mA.max_drawdown_pct).toFixed(2)}%`,
        b: `${toNum(mB.max_drawdown_pct).toFixed(2)}%`,
        delta: `${(toNum(mA.max_drawdown_pct) - toNum(mB.max_drawdown_pct)).toFixed(2)}%`,
      },
      {
        label: "Total NSE Costs",
        a: formatINR(mA.total_costs),
        b: formatINR(mB.total_costs),
        delta: formatSignedINR(toNum(mA.total_costs) - toNum(mB.total_costs)),
      },
    ];
    return rows;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-base font-bold text-ink-primary">
            <FlaskConical className="h-4 w-4 text-brand" />
            Strategy Lab & Historical Backtester
          </h1>
          <p className="text-[11px] text-ink-muted">
            200+ bar look-ahead-free simulation with NSE fees, slippage, In-Sample vs
            Out-of-Sample & regime splits
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-1 font-medium text-bull">
            <ShieldCheck className="h-3.5 w-3.5" />
            Look-Ahead Free (Signal t → Fill t+1 Open)
            <ExplainBadge topic="look_ahead" />
          </span>
        </div>
      </div>

      <ErrorBanner error={error} />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* Left: Backtest Configuration Form */}
        <section className="panel p-4 xl:col-span-4">
          <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-ink-secondary">
            Simulation Parameters
          </h2>

          <form onSubmit={handleRunBacktest} className="space-y-3 text-xs">
            <div>
              <label className="mb-1 block text-ink-secondary">Run Name</label>
              <input
                type="text"
                aria-label="Run Name"
                value={runName}
                onChange={(e) => setRunName(e.target.value)}
                className="input-terminal w-full px-3 py-1.5"
                required
              />
            </div>

            <div>
              <div className="mb-1 flex items-center gap-1">
                <label className="text-ink-secondary">Strategy Template</label>
                <HelpTip topic="backtest_strategy_template" />
              </div>
              <select
                aria-label="Strategy Template"
                value={template}
                onChange={(e) => setTemplate(e.target.value as StrategyTemplate)}
                className="input-terminal w-full px-2.5 py-1.5"
              >
                {Object.entries(TEMPLATE_INFO).map(([key, info]) => (
                  <option key={key} value={key}>
                    {info.label}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-[10px] text-ink-muted">
                {TEMPLATE_INFO[template].description}
              </p>
            </div>

            {template === "EMA_CROSS" && (
              <div className="grid grid-cols-2 gap-2 rounded border border-subtle bg-elevated/50 p-2">
                <div>
                  <label className="mb-1 block text-[10px] text-ink-muted">
                    Fast EMA
                  </label>
                  <input
                    type="number"
                    aria-label="Fast EMA"
                    min="3"
                    max="100"
                    value={fastEma}
                    onChange={(e) => setFastEma(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[10px] text-ink-muted">
                    Slow EMA
                  </label>
                  <input
                    type="number"
                    aria-label="Slow EMA"
                    min="10"
                    max="200"
                    value={slowEma}
                    onChange={(e) => setSlowEma(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1"
                  />
                </div>
              </div>
            )}

            {template === "RSI_MEAN_REVERSION" && (
              <div className="grid grid-cols-2 gap-2 rounded border border-subtle bg-elevated/50 p-2">
                <div>
                  <div className="mb-1 flex items-center gap-1">
                    <label className="text-[10px] text-ink-muted">
                      RSI Oversold (&lt;)
                    </label>
                    <HelpTip topic="backtest_rsi_buy_threshold" />
                  </div>
                  <input
                    type="number"
                    aria-label="RSI Oversold"
                    min="10"
                    max="50"
                    value={rsiOversold}
                    onChange={(e) => setRsiOversold(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[10px] text-ink-muted">
                    RSI Exit (&gt;)
                  </label>
                  <input
                    type="number"
                    aria-label="RSI Exit"
                    min="50"
                    max="90"
                    value={rsiOverbought}
                    onChange={(e) => setRsiOverbought(e.target.value)}
                    className="input-terminal num-mono w-full px-2 py-1"
                  />
                </div>
              </div>
            )}

            <div>
              <div className="mb-1 flex items-center justify-between">
                <label className="text-ink-secondary">
                  NSE Symbols (1–15)
                </label>
                <span className="text-[10px] text-ink-muted">Comma separated</span>
              </div>
              <input
                type="text"
                aria-label="NSE Symbols"
                value={symbolsText}
                onChange={(e) => setSymbolsText(e.target.value)}
                className="input-terminal font-mono w-full px-2.5 py-1.5 uppercase"
                required
              />
              <div className="mt-1.5 flex flex-wrap gap-1">
                {Object.entries(UNIVERSE_PRESETS).map(([preset, list]) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setSymbolsText(list.join(", "))}
                    className="rounded border border-subtle bg-elevated px-1.5 py-0.5 text-[10px] text-ink-secondary hover:border-brand/50 hover:text-brand"
                  >
                    {preset}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  Exchange
                </label>
                <select
                  aria-label="Exchange"
                  value={exchange}
                  onChange={(e) => setExchange(e.target.value as Exchange)}
                  className="input-terminal w-full px-2 py-1.5"
                >
                  <option value="NSE">NSE</option>
                  <option value="BSE">BSE</option>
                </select>
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">Timeframe</label>
                  <HelpTip topic="backtest_timeframe" />
                </div>
                <select
                  aria-label="Timeframe"
                  value={timeframe}
                  onChange={(e) => setTimeframe(e.target.value)}
                  className="input-terminal w-full px-2 py-1.5"
                >
                  <option value="1d">1d (Daily Positional)</option>
                  <option value="1wk">1wk (Weekly Multi-Month)</option>
                  <option value="1mo">1mo (Monthly Long-Term)</option>
                  <option value="1h">1h</option>
                  <option value="15m">15m</option>
                </select>
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">Fee Profile</label>
                  <HelpTip topic="backtest_fee_profile" />
                </div>
                <select
                  aria-label="Fee Profile"
                  value={chargeProfile}
                  onChange={(e) =>
                    setChargeProfile(e.target.value as ChargeProfile)
                  }
                  className="input-terminal w-full px-2 py-1.5"
                >
                  <option value="NSE_CNC">NSE_CNC</option>
                  <option value="NSE_MIS">NSE_MIS</option>
                  <option value="RAW">RAW</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  Start Date
                </label>
                <input
                  type="date"
                  aria-label="Start Date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                  required
                />
              </div>
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  End Date
                </label>
                <input
                  type="date"
                  aria-label="End Date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                  required
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-1 text-[10px]">
              <span className="text-ink-muted">Date Window Presets</span>
              <div className="flex gap-1">
                {[
                  { label: "1Y", years: 1 },
                  { label: "2Y", years: 2 },
                  { label: "5Y", years: 5 },
                  { label: "10Y", years: 10 },
                ].map((rng) => (
                  <button
                    key={rng.label}
                    type="button"
                    onClick={() => {
                      const e = new Date();
                      const s = new Date();
                      s.setFullYear(e.getFullYear() - rng.years);
                      setStartDate(s.toISOString().slice(0, 10));
                      setEndDate(e.toISOString().slice(0, 10));
                    }}
                    className="rounded border border-subtle bg-elevated px-1.5 py-0.5 font-mono text-ink-secondary hover:border-brand/50 hover:text-brand"
                  >
                    {rng.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  Initial Capital (₹)
                </label>
                <input
                  type="number"
                  aria-label="Initial Capital"
                  min="1000"
                  step="1000"
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
              <div>
                <label className="mb-1 flex items-center text-[10px] text-ink-muted">
                  In-Sample Split <ExplainBadge topic="oos" />
                </label>
                <input
                  type="number"
                  aria-label="In-Sample Split"
                  step="0.05"
                  min="0.4"
                  max="0.95"
                  value={inSampleRatio}
                  onChange={(e) => setInSampleRatio(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
            </div>

            <div className="grid grid-cols-4 gap-2">
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">Size %</label>
                  <HelpTip topic="backtest_size_pct" />
                </div>
                <input
                  type="number"
                  aria-label="Position Size Percent"
                  min="2"
                  max="100"
                  value={positionSizePct}
                  onChange={(e) => setPositionSizePct(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">SL %</label>
                  <HelpTip topic="backtest_stop_loss_pct" />
                </div>
                <input
                  type="number"
                  aria-label="Stop Loss Percent"
                  step="0.5"
                  min="0.5"
                  max="50"
                  value={stopLossPct}
                  onChange={(e) => setStopLossPct(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
              <div>
                <label className="mb-1 block text-[10px] text-ink-muted">
                  Target %
                </label>
                <input
                  type="number"
                  aria-label="Target Percent"
                  step="0.5"
                  min="0.5"
                  max="100"
                  value={targetPct}
                  onChange={(e) => setTargetPct(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="text-[10px] text-ink-muted">Slip bps</label>
                  <HelpTip topic="backtest_slippage_bps" />
                </div>
                <input
                  type="number"
                  aria-label="Slippage Basis Points"
                  min="0"
                  max="200"
                  value={slippageBps}
                  onChange={(e) => setSlippageBps(e.target.value)}
                  className="input-terminal num-mono w-full px-2 py-1.5"
                />
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="submit"
                disabled={running}
                className="flex flex-1 items-center justify-center gap-2 rounded-md bg-brand py-2 font-bold text-slate-950 transition hover:opacity-90 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {running ? "Running Historical Simulation..." : "Run Backtest"}
              </button>
              <HelpTip topic="backtest_run" />
            </div>
          </form>
        </section>

        {/* Right: Results & Run A vs B Comparison */}
        <section className="space-y-4 xl:col-span-8">
          {/* Saved Run Picker + Compare A vs B */}
          <div className="panel flex flex-wrap items-center justify-between gap-3 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-ink-secondary">Run A:</span>
              <select
                aria-label="Run A"
                value={runAId}
                onChange={(e) => void selectRunA(e.target.value)}
                className="input-terminal max-w-[230px] px-2.5 py-1"
              >
                {savedRuns.length === 0 ? (
                  <option value="">No saved runs yet</option>
                ) : (
                  savedRuns.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.run_name} ({r.strategy_template} ·{" "}
                      {formatPct(r.metrics.net_return_pct)})
                    </option>
                  ))
                )}
              </select>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="flex items-center gap-1 font-semibold text-sky-700 dark:text-sky-400">
                <GitCompare className="h-3.5 w-3.5" /> Compare Run B:
                <HelpTip topic="backtest_compare_runs" />
              </span>
              <select
                aria-label="Compare Run B"
                value={runBId}
                onChange={(e) => void selectRunB(e.target.value)}
                className="input-terminal max-w-[230px] px-2.5 py-1"
              >
                <option value="">None (Single Run View)</option>
                {savedRuns
                  .filter((r) => r.id !== runAId)
                  .map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.run_name} ({r.strategy_template} ·{" "}
                      {formatPct(r.metrics.net_return_pct)})
                    </option>
                  ))}
              </select>
            </div>
          </div>

          {!runA ? (
            <div className="panel p-10 text-center text-xs text-ink-muted">
              Configure a strategy on the left and click <strong>Run Backtest</strong> to
              evaluate historical performance across In-Sample, Out-of-Sample, and Bull/Bear
              regimes.
            </div>
          ) : (
            <>
              {/* Survivorship Caveat Banner */}
              <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-200">
                <div className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
                  <div>
                    <span className="font-semibold">
                      Survivorship Bias & Universe Caveat
                    </span>
                    <ExplainBadge topic="survivorship" />:{" "}
                    <span className="text-ink-secondary">{runA.universe_caveat}</span>{" "}
                    <span className="font-mono text-[10px] text-ink-muted">
                      (Source: {runA.data_source} · In-Sample cutoff:{" "}
                      {runA.in_sample_cutoff ?? "N/A"})
                    </span>
                  </div>
                </div>
              </div>

              {/* Headline Metrics */}
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
                <div className="panel p-3">
                  <div className="text-[10px] text-ink-muted">Net Return</div>
                  <div
                    className={cn(
                      "num-mono mt-0.5 text-sm font-bold",
                      toNum(runA.metrics.net_return_pct) >= 0
                        ? "text-bull"
                        : "text-bear"
                    )}
                  >
                    {formatPct(runA.metrics.net_return_pct)}
                  </div>
                  <div className="num-mono text-[10px] text-ink-muted">
                    Final {formatINR(runA.metrics.final_equity)}
                  </div>
                </div>
                <div className="panel p-3">
                  <div className="text-[10px] text-ink-muted">Win Rate</div>
                  <div className="num-mono mt-0.5 text-sm font-bold">
                    {toNum(runA.metrics.win_rate_pct).toFixed(1)}%
                  </div>
                  <div className="num-mono text-[10px] text-ink-muted">
                    {runA.metrics.winning_trades}W / {runA.metrics.losing_trades}L
                  </div>
                </div>
                <div className="panel p-3">
                  <div className="flex items-center text-[10px] text-ink-muted">
                    Profit Factor <ExplainBadge topic="profit_factor" />
                  </div>
                  <div className="num-mono mt-0.5 text-sm font-bold text-brand">
                    {runA.metrics.profit_factor
                      ? toNum(runA.metrics.profit_factor).toFixed(2)
                      : "∞"}
                  </div>
                  <div className="num-mono text-[10px] text-ink-muted">
                    {runA.metrics.total_trades} trades
                  </div>
                </div>
                <div className="panel p-3">
                  <div className="flex items-center text-[10px] text-ink-muted">
                    Sharpe / Sortino <ExplainBadge topic="sharpe" />
                  </div>
                  <div className="num-mono mt-0.5 text-sm font-bold">
                    {toNum(runA.metrics.sharpe_ratio).toFixed(2)} /{" "}
                    {toNum(runA.metrics.sortino_ratio).toFixed(2)}
                  </div>
                  <div className="num-mono text-[10px] text-ink-muted">
                    Exp: {formatSignedINR(runA.metrics.expectancy)}
                  </div>
                </div>
                <div className="panel p-3">
                  <div className="flex items-center text-[10px] text-ink-muted">
                    Max Drawdown <ExplainBadge topic="max_drawdown" />
                  </div>
                  <div className="num-mono mt-0.5 text-sm font-bold text-bear">
                    -{toNum(runA.metrics.max_drawdown_pct).toFixed(2)}%
                  </div>
                  <div className="num-mono text-[10px] text-ink-muted">
                    {formatINR(runA.metrics.max_drawdown_inr)}
                  </div>
                </div>
                <div className="panel p-3">
                  <div className="flex items-center gap-1 text-[10px] text-ink-muted">
                    Total NSE Costs <HelpTip topic="backtest_total_costs" />
                  </div>
                  <div className="num-mono mt-0.5 text-sm font-bold text-warn">
                    {formatINR(runA.metrics.total_costs)}
                  </div>
                  <div className="font-mono text-[10px] text-ink-muted">
                    {runA.charge_profile} · {toNum(runA.slippage_bps)}bps
                  </div>
                </div>
              </div>

              {/* Equity Curve (with optional Run B overlay) */}
              <div className="panel p-3.5">
                <div className="mb-2 flex items-center justify-between text-xs">
                  <span className="font-semibold text-ink-secondary">
                    Equity Curve ·{" "}
                    <span className="text-bull">{runA.run_name}</span>
                    {runB && (
                      <>
                        {" "}
                        vs <span className="text-sky-700 dark:text-sky-400">{runB.run_name}</span>
                      </>
                    )}
                  </span>
                </div>
                <EquityCurveChart
                  points={runA.equity_curve}
                  comparePoints={runB?.equity_curve}
                  primaryLabel={runA.run_name}
                  compareLabel={runB?.run_name}
                  height={250}
                />
              </div>

              {/* Strategy A vs B Side-by-Side Comparison */}
              {runB && (
                <div className="panel p-3.5">
                  <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-ink-secondary">
                    Strategy A vs Strategy B Comparison
                  </h3>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                          <th className="py-2 pr-2">Metric</th>
                          <th className="py-2 px-2 text-right text-bull">
                            {runA.run_name}
                          </th>
                          <th className="py-2 px-2 text-right text-sky-700 dark:text-sky-400">
                            {runB.run_name}
                          </th>
                          <th className="py-2 pl-2 text-right">Delta (A - B)</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-subtle/60">
                        {buildComparisonRows(runA.metrics, runB.metrics).map((r) => (
                          <tr key={r.label}>
                            <td className="py-2 pr-2 text-ink-secondary">{r.label}</td>
                            <td className="num-mono py-2 px-2 text-right">{r.a}</td>
                            <td className="num-mono py-2 px-2 text-right">{r.b}</td>
                            <td className="num-mono py-2 pl-2 text-right font-semibold text-brand">
                              {r.delta}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* In-Sample vs Out-of-Sample + Regime Breakdown */}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="panel p-3.5">
                  <h3 className="mb-2 flex items-center text-xs font-bold uppercase tracking-wider text-ink-secondary">
                    In-Sample vs Out-of-Sample Split <ExplainBadge topic="oos" />
                  </h3>
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                        <th className="py-1.5 pr-3">Metric</th>
                        <th className="py-1.5 px-3 text-right">In-Sample</th>
                        <th className="py-1.5 pl-3 text-right">Out-of-Sample</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/60">
                      {renderMetricCell(
                        "Total Trades",
                        String(runA.in_sample_metrics.total_trades),
                        String(runA.out_of_sample_metrics.total_trades)
                      )}
                      {renderMetricCell(
                        "Win Rate %",
                        `${toNum(runA.in_sample_metrics.win_rate_pct).toFixed(1)}%`,
                        `${toNum(runA.out_of_sample_metrics.win_rate_pct).toFixed(1)}%`
                      )}
                      {renderMetricCell(
                        "Net Return %",
                        formatPct(runA.in_sample_metrics.net_return_pct),
                        formatPct(runA.out_of_sample_metrics.net_return_pct),
                        true,
                        toNum(runA.out_of_sample_metrics.net_return_pct)
                      )}
                      {renderMetricCell(
                        "Profit Factor",
                        runA.in_sample_metrics.profit_factor
                          ? toNum(runA.in_sample_metrics.profit_factor).toFixed(2)
                          : "∞",
                        runA.out_of_sample_metrics.profit_factor
                          ? toNum(runA.out_of_sample_metrics.profit_factor).toFixed(2)
                          : "∞"
                      )}
                      {renderMetricCell(
                        "Sharpe Ratio",
                        toNum(runA.in_sample_metrics.sharpe_ratio).toFixed(2),
                        toNum(runA.out_of_sample_metrics.sharpe_ratio).toFixed(2),
                        true,
                        toNum(runA.out_of_sample_metrics.sharpe_ratio)
                      )}
                      {renderMetricCell(
                        "Max Drawdown %",
                        `${toNum(runA.in_sample_metrics.max_drawdown_pct).toFixed(2)}%`,
                        `${toNum(runA.out_of_sample_metrics.max_drawdown_pct).toFixed(2)}%`,
                        false
                      )}
                    </tbody>
                  </table>
                </div>

                <div className="panel p-3.5">
                  <div className="mb-2 flex items-center gap-1">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-ink-secondary">
                      Market Regime Breakdown (Bull / Bear / Sideways)
                    </h3>
                    <HelpTip topic="backtest_regime" />
                  </div>
                  {runA.regime_breakdown.length === 0 ? (
                    <div className="py-8 text-center text-xs text-ink-muted">
                      No regime buckets recorded for this run.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {runA.regime_breakdown.map((reg) => {
                        const pnl = toNum(reg.net_pnl);
                        return (
                          <div
                            key={reg.regime}
                            className="flex items-center justify-between rounded border border-subtle bg-elevated/50 px-3 py-2.5 text-xs"
                          >
                            <div>
                              <span className="font-mono font-bold text-ink-primary">
                                {reg.regime}
                              </span>
                              <div className="text-[10px] text-ink-muted">
                                {reg.trades} trades · Win Rate{" "}
                                {toNum(reg.win_rate_pct).toFixed(1)}%
                              </div>
                            </div>
                            <div
                              className={cn(
                                "num-mono font-bold",
                                pnl >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatSignedINR(pnl)}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>

              {/* Simulated Trade Ledger */}
              <div className="panel p-3.5">
                <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-ink-secondary">
                      Simulated Trades ({filteredTrades.length})
                    </h3>
                    <div className="inline-flex rounded border border-subtle bg-elevated p-0.5 text-[10px]">
                      {(["ALL", "IN_SAMPLE", "OUT_OF_SAMPLE"] as const).map((sp) => (
                        <button
                          key={sp}
                          type="button"
                          onClick={() => setTradeSplitFilter(sp)}
                          className={cn(
                            "rounded px-2 py-0.5 font-medium",
                            tradeSplitFilter === sp
                              ? "bg-brand text-slate-950"
                              : "text-ink-secondary"
                          )}
                        >
                          {sp}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={handleExportTradesCsv}
                      className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 text-[11px] hover:border-brand/50"
                    >
                      <Download className="h-3 w-3" />
                      Export Trades CSV
                    </button>
                    <HelpTip topic="backtest_export_csv" />
                  </div>
                </div>

                <div className="max-h-80 overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-subtle text-[10px] uppercase text-ink-muted">
                        <th className="py-2 pr-2">Symbol</th>
                        <th className="py-2 px-2">Split / Regime</th>
                        <th className="py-2 px-2">Entry → Exit</th>
                        <th className="py-2 px-2 text-right">Qty</th>
                        <th className="py-2 px-2 text-right">Entry / Exit ₹</th>
                        <th className="py-2 px-2 text-right">
                          <span className="inline-flex items-center gap-1">
                            R
                            <HelpTip topic="backtest_r_multiple" />
                          </span>
                        </th>
                        <th className="py-2 px-2 text-right">Net P&L</th>
                        <th className="py-2 pl-2">
                          <span className="inline-flex items-center gap-1">
                            Reason
                            <HelpTip topic="backtest_exit_reasons" />
                          </span>
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-subtle/60">
                      {filteredTrades.slice(0, 120).map((t, i) => {
                        const pnl = toNum(t.net_pnl);
                        return (
                          <tr key={`${t.symbol}-${t.entry_ts}-${i}`} className="hover:bg-elevated/40">
                            <td className="py-1.5 pr-2 font-semibold">{t.symbol}</td>
                            <td className="py-1.5 px-2 text-[10px]">
                              <span className="rounded bg-elevated px-1.5 py-0.5 font-mono">
                                {t.sample_split}
                              </span>{" "}
                              <span className="text-ink-muted">{t.regime_label}</span>
                            </td>
                            <td className="py-1.5 px-2 text-[10px] text-ink-muted">
                              {formatDateTimeIST(t.entry_ts, { dateOnly: true })} →{" "}
                              {formatDateTimeIST(t.exit_ts, { dateOnly: true })}
                            </td>
                            <td className="num-mono py-1.5 px-2 text-right">
                              {toNum(t.quantity)}
                            </td>
                            <td className="num-mono py-1.5 px-2 text-right text-[11px]">
                              {formatINR(t.entry_price)} → {formatINR(t.exit_price)}
                            </td>
                            <td className="num-mono py-1.5 px-2 text-right">
                              {toNum(t.r_multiple).toFixed(2)}R
                            </td>
                            <td
                              className={cn(
                                "num-mono py-1.5 px-2 text-right font-semibold",
                                pnl >= 0 ? "text-bull" : "text-bear"
                              )}
                            >
                              {formatSignedINR(pnl)}
                            </td>
                            <td className="py-1.5 pl-2 font-mono text-[10px] text-ink-secondary">
                              {t.exit_reason}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
