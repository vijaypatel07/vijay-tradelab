// @vitest-environment jsdom
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  StockSignalCard,
  isIndexSymbol,
  safeHttpUrl,
} from "@/components/StockSignalCard";
import { ApiError, quantApi } from "@/lib/api";
import type {
  SignalChecklistItem,
  SignalContext,
  SignalResponse,
  SignalTradePlan,
} from "@/types/api";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const PASS_ITEM: SignalChecklistItem = {
  key: "trend_close_above_slow",
  category: "trend",
  label: "Close > EMA50",
  passed: true,
  detail: "Close 198.59 vs EMA50 180.00",
  mandatory: true,
  weight: 1,
};

const FAIL_ITEM: SignalChecklistItem = {
  key: "setup_a_trigger",
  category: "setup",
  label: "Close > prior day high",
  passed: false,
  detail: "Close 190.00 vs prior high 195.00",
  mandatory: true,
  weight: 1,
};

const BUY_PLAN: SignalTradePlan = {
  mode: "swing",
  setup: "B",
  entry: "198.60",
  stop_loss: "194.05",
  target_1: "205.45",
  target_2: "212.25",
  quantity: 100,
  risk_per_share: "4.55",
  risk_amount: "455.00",
  position_value: "19860.00",
  reward_risk_t1: "1.50",
  reward_risk_t2: "3.00",
  capital: "500000.00",
  tick_size: "0.05",
  resistance: "212.25",
  atr: "6.10",
  binding_cap: "RISK",
  entry_type: "NEXT_OPEN_REFERENCE",
};

function makeContext(overrides: Partial<SignalContext> = {}): SignalContext {
  return {
    enabled: false,
    decision: {
      core_status: "BUY",
      final_status: "BUY",
      downgraded: false,
      downgrade_reason: null,
      reasons: [],
      rules: [],
      flags: [],
    },
    flags: [],
    downgrade_reason: null,
    rules: [],
    sources: [
      { name: "Google News RSS", status: "DISABLED", detail: "Context layer disabled in config.", as_of: null, url: null },
      { name: "Delivery percentage", status: "NO_DATA", detail: "No data (provider timeout)", as_of: null, url: null },
    ],
    news: { enabled: false, status: "DISABLED", items: [], severe_count: 0, sources: [] },
    institutions: {
      enabled: false,
      status: "DISABLED",
      as_of: null,
      shareholding_lag_days: null,
      shareholding: [],
      delivery_latest_pct: null,
      delivery_avg_pct: null,
      deals: [],
      fno: null,
      flows: null,
      sources: [],
    },
    social: {
      enabled: false,
      status: "DISABLED",
      spike: false,
      euphoria: false,
      euphoria_detail: "",
      trends: null,
      reddit: null,
      sources: [],
    },
    ...overrides,
  };
}

function makeResponse(overrides: Partial<SignalResponse> = {}): SignalResponse {
  return {
    symbol: "TEST",
    exchange: "NSE",
    company_name: "Test Industries Ltd",
    mode: "swing",
    status: "BUY",
    confidence: 94,
    confidence_note:
      "Rule confidence: deterministic weighted checklist score (0-100), not a calibrated probability.",
    summary: "Swing BUY — Setup B breakout confirmed above EMA50; plan valid.",
    reasons_passed: [PASS_ITEM],
    reasons_failed: [FAIL_ITEM],
    regime: {
      as_of: "2025-08-08",
      allow_new_buy: true,
      nifty_close: 24850.25,
      nifty_sma: 24100.1,
      nifty_ma_length: 200,
      nifty_above_sma: true,
      breadth_pct: 62.5,
      breadth_min_pct: 40,
      breadth_available: true,
      breadth_coverage_pct: 90,
      breadth_ma_length: 50,
      flags: [],
      explanation: "Nifty 24,850.25 > 200-DMA 24,100.10; breadth 62.5% >= 40.0% → new BUY allowed.",
    },
    setup: "B",
    plan: BUY_PLAN,
    backtest_stats: {
      sample_size: 263,
      period: { start: "2016-01-01", end: "2026-12-18", split_date: "2023-09-01", split_fraction: 0.7 },
      all: {
        sample_size: 263,
        trade_count: 263,
        win_rate_pct: 44.5,
        avg_r: -0.1605,
        expectancy_r: -0.1605,
        profit_factor: 0.69,
        max_drawdown_r: 12.4,
        total_r: -42.2,
        total_net_pnl: -193307,
        avg_holding_days: 7.8,
        top5_profit_share_pct: null,
      },
      in_sample: {
        sample_size: 184,
        trade_count: 168,
        win_rate_pct: 43.2,
        avg_r: -0.171,
        expectancy_r: -0.171,
        profit_factor: 0.65,
        max_drawdown_r: 10.1,
        total_r: -30,
        total_net_pnl: -120000,
        avg_holding_days: 7.5,
        top5_profit_share_pct: null,
      },
      out_of_sample: {
        sample_size: 78,
        trade_count: 95,
        win_rate_pct: 46.1,
        avg_r: -0.145,
        expectancy_r: -0.145,
        profit_factor: 0.72,
        max_drawdown_r: 8.2,
        total_r: -12,
        total_net_pnl: -73000,
        avg_holding_days: 8.1,
        top5_profit_share_pct: null,
      },
      caveats: ["Survivorship bias warning: today's Nifty 500 membership is applied historically."],
      generated_at: "2026-12-20T08:00:00+05:30",
      config_hash: "hash123",
    },
    reference_close: 198.5863,
    price_basis: "adjusted",
    data_source: "YFINANCE",
    data_timestamp: "2025-08-08T15:30:00+05:30",
    weekly_completed_through: "2025-08-08",
    flags: ["results_calendar_unknown"],
    context: makeContext(),
    disclaimer: "Personal use, not investment advice",
    ...overrides,
  };
}

function mockGetSignal(impl: (...args: unknown[]) => Promise<SignalResponse>) {
  const fn = vi.fn(impl);
  vi.spyOn(quantApi, "getSignal").mockImplementation(
    fn as unknown as typeof quantApi.getSignal
  );
  return fn;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("StockSignalCard helpers", () => {
  it("detects indices and only allows http(s) links", () => {
    expect(isIndexSymbol("^NSEI")).toBe(true);
    expect(isIndexSymbol("NIFTY_FIN_SERVICE")).toBe(true);
    expect(isIndexSymbol("SENSEX")).toBe(true);
    expect(isIndexSymbol("RELIANCE")).toBe(false);
    expect(isIndexSymbol("TCS.NS")).toBe(false);
    expect(safeHttpUrl("https://example.com/a")).toBe("https://example.com/a");
    expect(safeHttpUrl("http://example.com")).toBe("http://example.com");
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("")).toBeNull();
  });
});

describe("StockSignalCard", () => {
  it("auto-loads the Swing tab on mount and renders BUY plan, confidence, regime, stats, context and disclaimer", async () => {
    const getSignal = mockGetSignal(async () => makeResponse());
    render(<StockSignalCard symbol="TEST" exchange="NSE" />);

    expect(await screen.findByTestId("stock-signal-card")).toBeTruthy();
    expect(getSignal).toHaveBeenCalledTimes(1);
    const [symbol, mode, options] = getSignal.mock.calls[0] as unknown as [
      string,
      string,
      { exchange: string; refresh: boolean; signal: AbortSignal }
    ];
    expect(symbol).toBe("TEST");
    expect(mode).toBe("swing");
    expect(options.exchange).toBe("NSE");
    expect(options.refresh).toBe(false);
    expect(options.signal).toBeInstanceOf(AbortSignal);

    expect(screen.getByTestId("signal-status-badge").textContent).toContain("BUY");
    expect(screen.getByTestId("signal-confidence").textContent).toContain("94%");
    expect(screen.getByTestId("signal-confidence").textContent).toContain(
      "Rule confidence (deterministic, not calibrated)"
    );
    expect(screen.getByTestId("signal-summary").textContent).toContain("Swing BUY");

    const plan = screen.getByTestId("trade-plan");
    expect(within(plan).getByText("Entry (next-open reference)")).toBeTruthy();
    expect(within(plan).getByText("₹198.60")).toBeTruthy();
    expect(within(plan).getByText("Stop-loss")).toBeTruthy();
    expect(within(plan).getByText("Target 1")).toBeTruthy();
    expect(within(plan).getByText("Target 2")).toBeTruthy();
    expect(within(plan).getByText(/100 shares/)).toBeTruthy();
    expect(within(plan).getByText("Risk amount")).toBeTruthy();
    expect(within(plan).getByText(/1 : 1\.50/)).toBeTruthy();

    expect(screen.getByTestId("regime-banner").textContent).toContain("new BUY allowed");
    expect(screen.getByTestId("regime-banner").textContent).toContain("62.5% vs min 40.0%");
    expect(screen.getByTestId("regime-banner").textContent).toContain("200-DMA");

    expect(screen.getByTestId("backtest-sample-size").textContent).toContain("263");
    const stats = screen.getByTestId("backtest-stats");
    expect(stats.textContent).toContain("In-sample");
    expect(stats.textContent).toContain("Out-of-sample");
    expect(stats.textContent).toContain("2023-09-01");
    expect(stats.textContent).toContain("Max DD (R)");

    expect(screen.getByTestId("checklist-trend_close_above_slow").textContent).toContain("Pass");
    expect(screen.getByTestId("checklist-setup_a_trigger").textContent).toContain("Fail");

    const context = screen.getByTestId("signal-context");
    expect(context.textContent).toContain("Core BUY → final BUY (unchanged)");
    expect(context.textContent).toContain(
      "No data — disabled (Context layer disabled in config.)"
    );
    expect(context.textContent).toContain("No data — No data (provider timeout)");

    expect(screen.getByTestId("signal-disclaimer").textContent).toBe(
      "Personal use, not investment advice"
    );
  });

  it("loads Positional on tab switch, caches per tab and refetches on Refresh", async () => {
    const getSignal = mockGetSignal(async (_symbol, mode) => {
      if (mode === "positional") {
        return makeResponse({
          mode: "positional",
          summary: "Positional WAIT summary",
          confidence: 55,
          setup: "A",
          plan: null,
          status: "WAIT",
        });
      }
      return makeResponse();
    });
    render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    await screen.findByTestId("trade-plan");

    fireEvent.click(screen.getByRole("tab", { name: /Positional/i }));
    await waitFor(() => {
      expect(screen.getByTestId("signal-summary").textContent).toContain(
        "Positional WAIT summary"
      );
    });
    expect(screen.queryByTestId("trade-plan")).toBeNull();
    expect(getSignal).toHaveBeenCalledTimes(2);
    expect((getSignal.mock.calls[1] as unknown[])[1]).toBe("positional");

    // Switch back to Swing: cached response is used without another request.
    fireEvent.click(screen.getByRole("tab", { name: /Swing/i }));
    await screen.findByTestId("trade-plan");
    expect(getSignal).toHaveBeenCalledTimes(2);

    // Explicit refresh bypasses cache and passes refresh=true.
    fireEvent.click(screen.getByRole("button", { name: /Refresh signal/i }));
    await waitFor(() => expect(getSignal).toHaveBeenCalledTimes(3));
    const refreshOptions = (getSignal.mock.calls[2] as unknown[])[2] as {
      refresh: boolean;
    };
    expect(refreshOptions.refresh).toBe(true);
    await screen.findByTestId("trade-plan");
  });

  it("auto-loads again when symbol or exchange changes", async () => {
    const getSignal = mockGetSignal(async (symbol) =>
      makeResponse({
        symbol: String(symbol),
        summary: `Summary for ${String(symbol)}`,
      })
    );
    const { rerender } = render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    await screen.findByTestId("trade-plan");
    expect(getSignal).toHaveBeenCalledTimes(1);

    rerender(<StockSignalCard symbol="OTHER" exchange="NSE" />);
    await waitFor(() =>
      expect(screen.getByTestId("signal-summary").textContent).toContain(
        "Summary for OTHER"
      )
    );
    expect(getSignal).toHaveBeenCalledTimes(2);

    rerender(<StockSignalCard symbol="OTHER" exchange="BSE" />);
    await waitFor(() => expect(getSignal).toHaveBeenCalledTimes(3));
    const options = (getSignal.mock.calls[2] as unknown[])[2] as { exchange: string };
    expect(options.exchange).toBe("BSE");
  });

  it("aborts stale requests when switching tabs and ignores late responses", async () => {
    const swingDeferred = deferred<SignalResponse>();
    const positionalDeferred = deferred<SignalResponse>();
    const signals: AbortSignal[] = [];
    const getSignal = mockGetSignal((_symbol, mode, options) => {
      const signal = (options as { signal: AbortSignal }).signal;
      signals.push(signal);
      return mode === "swing" ? swingDeferred.promise : positionalDeferred.promise;
    });

    render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    await waitFor(() => expect(getSignal).toHaveBeenCalledTimes(1));
    expect(signals[0].aborted).toBe(false);

    fireEvent.click(screen.getByRole("tab", { name: /Positional/i }));
    await waitFor(() => expect(getSignal).toHaveBeenCalledTimes(2));
    expect(signals[0].aborted).toBe(true);

    positionalDeferred.resolve(
      makeResponse({
        mode: "positional",
        summary: "Fresh positional result",
        plan: null,
        status: "WAIT",
      })
    );
    await waitFor(() =>
      expect(screen.getByTestId("signal-summary").textContent).toContain(
        "Fresh positional result"
      )
    );

    // Late swing response must not overwrite the positional tab.
    swingDeferred.resolve(makeResponse({ summary: "Stale swing result" }));
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(screen.getByTestId("signal-summary").textContent).toContain(
      "Fresh positional result"
    );
    expect(screen.getByTestId("signal-status-badge").textContent).toContain("WAIT");
  });

  it.each(["WAIT", "AVOID"] as const)(
    "never renders trade-plan fields for %s",
    async (status) => {
      mockGetSignal(async () =>
        makeResponse({
          status,
          plan: null,
          confidence: status === "WAIT" ? 48 : 12,
          summary: `${status} summary`,
          reasons_passed: [PASS_ITEM],
          reasons_failed: [FAIL_ITEM],
        })
      );
      const { container } = render(<StockSignalCard symbol="TEST" exchange="NSE" />);
      await screen.findByTestId("stock-signal-card");
      await waitFor(() =>
        expect(screen.getByTestId("signal-status-badge").textContent).toContain(status)
      );
      expect(screen.queryByTestId("trade-plan")).toBeNull();
      const text = container.textContent || "";
      expect(text).not.toContain("Entry (next-open reference)");
      expect(text).not.toContain("Stop-loss");
      expect(text).not.toContain("Target 1");
      expect(text).not.toContain("Target 2");
      expect(text).not.toContain("Risk amount");
      expect(text).not.toContain("Reward:risk T1");
      expect(text).not.toContain("₹198.60");
      expect(text).not.toContain("₹205.45");
      // Checklist and confidence remain visible without levels.
      expect(screen.getByTestId("signal-confidence").textContent).toContain(
        "Rule confidence (deterministic, not calibrated)"
      );
      expect(screen.getByTestId("checklist-setup_a_trigger")).toBeTruthy();
      expect(screen.getByTestId("signal-disclaimer").textContent).toBe(
        "Personal use, not investment advice"
      );
    }
  );

  it("renders an error state with no levels when BUY is missing its plan", async () => {
    mockGetSignal(async () => makeResponse({ status: "BUY", plan: null }));
    const { container } = render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    expect(await screen.findByTestId("missing-plan-error")).toBeTruthy();
    expect(screen.queryByTestId("trade-plan")).toBeNull();
    const text = container.textContent || "";
    expect(text).not.toContain("Entry (next-open reference)");
    expect(text).not.toContain("Stop-loss");
    expect(text).not.toContain("Target 1");
  });

  it("hides itself for index symbols without calling the API", () => {
    const getSignal = mockGetSignal(async () => makeResponse());
    const { container } = render(<StockSignalCard symbol="^NSEI" exchange="NSE" />);
    expect(container.firstChild).toBeNull();
    expect(getSignal).not.toHaveBeenCalled();
  });

  it("hides itself when the API returns INDEX_NOT_SUPPORTED", async () => {
    mockGetSignal(async () => {
      throw new ApiError("Index not supported", {
        status: 400,
        code: "INDEX_NOT_SUPPORTED",
      });
    });
    const { container } = render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    await waitFor(() => {
      expect(container.querySelector('[data-testid="stock-signal-card"]')).toBeNull();
    });
    expect(container.querySelector('[data-testid="signal-loading"]')).toBeNull();
  });

  it("shows a soft error banner with retry for provider failures", async () => {
    const getSignal = mockGetSignal(async () => {
      throw new ApiError("Market data unavailable", {
        status: 503,
        code: "MARKET_DATA_UNAVAILABLE",
      });
    });
    render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText(/Market data unavailable/i)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));
    await waitFor(() => expect(getSignal).toHaveBeenCalledTimes(2));
  });

  it("renders context downgrade, rules, safe source links and explicit no-data states", async () => {
    const context = makeContext({
      enabled: true,
      decision: {
        core_status: "BUY",
        final_status: "WAIT",
        downgraded: true,
        downgrade_reason: "Severe negative event (SEBI_ACTION): SEBI bars promoter",
        reasons: ["Severe negative event"],
        rules: [
          {
            rule_id: "news_severe_sebi_action",
            action: "AVOID",
            reason: "Severe negative event (SEBI_ACTION): SEBI bars promoter",
            detail: "SEBI bars promoter from markets.",
            source: "GOOGLE_NEWS",
          },
        ],
        flags: ["severe_negative_event"],
      },
      flags: ["severe_negative_event"],
      downgrade_reason: "Severe negative event (SEBI_ACTION): SEBI bars promoter",
      rules: [
        {
          rule_id: "news_severe_sebi_action",
          action: "AVOID",
          reason: "Severe negative event (SEBI_ACTION): SEBI bars promoter",
          detail: "SEBI bars promoter from markets.",
          source: "GOOGLE_NEWS",
        },
      ],
      sources: [
        {
          name: "Google News RSS",
          status: "OK",
          detail: "1 item(s) in last 7 day(s).",
          as_of: "2025-08-09T10:00:00+05:30",
          url: "https://example.com/news",
        },
        {
          name: "Delivery percentage",
          status: "NO_DATA",
          detail: "No data (provider timeout)",
          as_of: null,
          url: null,
        },
        {
          name: "Reddit mentions",
          status: "DISABLED",
          detail: "Disabled in config.",
          as_of: null,
          url: null,
        },
      ],
      news: {
        enabled: true,
        status: "OK",
        severe_count: 1,
        sources: [],
        items: [
          {
            title: "SEBI bars promoter for accounting fraud",
            url: "https://example.com/news",
            published_at: "2025-08-08T12:30:00+05:30",
            source: "GOOGLE_NEWS",
            publisher: "Example News",
            raw_text: "SEBI bars promoter for accounting fraud",
            event_type: "SEBI_ACTION",
            direction: "NEGATIVE",
            severity: "SEVERE",
            summary: "SEBI bars promoter.",
            classification: "KEYWORD",
            severe: true,
          },
          {
            title: "Unsafe link headline",
            url: "javascript:alert(1)",
            published_at: "2025-08-08T11:30:00+05:30",
            source: "GOOGLE_NEWS",
            publisher: "Example News",
            raw_text: "Unsafe link headline",
            event_type: "OTHER",
            direction: "NEUTRAL",
            severity: "LOW",
            summary: "No material event.",
            classification: "KEYWORD",
            severe: false,
          },
        ],
      },
    });
    mockGetSignal(async () =>
      makeResponse({
        status: "WAIT",
        plan: null,
        summary: "Context downgraded core BUY",
        context,
      })
    );
    render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    const section = await screen.findByTestId("signal-context");
    expect(section.textContent).toContain("Core BUY → final WAIT (downgraded)");
    expect(screen.getByTestId("context-downgrade-reason").textContent).toContain(
      "SEBI bars promoter"
    );
    expect(section.textContent).toContain("news_severe_sebi_action");
    expect(section.textContent).toContain("No data — No data (provider timeout)");
    expect(section.textContent).toContain("No data — disabled (Disabled in config.)");
    const safeLinks = within(section)
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href") === "https://example.com/news");
    expect(safeLinks.length).toBeGreaterThanOrEqual(2);
    safeLinks.forEach((link) => {
      expect(link.getAttribute("target")).toBe("_blank");
      expect(link.getAttribute("rel")).toContain("noopener");
    });
    expect(
      within(section).queryByRole("link", { name: /Unsafe link headline/i })
    ).toBeNull();
    expect(section.textContent).toContain("Unsafe link headline");
    expect(section.textContent).toContain("Severe");
    // Price levels never appear for the downgraded WAIT.
    expect(screen.queryByTestId("trade-plan")).toBeNull();
  });

  it("renders regime flags, price scale mismatch warning and missing backtest stats", async () => {
    mockGetSignal(async () =>
      makeResponse({
        flags: ["price_scale_mismatch", "breadth_unavailable"],
        backtest_stats: null,
        regime: {
          as_of: "2025-08-08",
          allow_new_buy: false,
          nifty_close: 24000,
          nifty_sma: 24500,
          nifty_ma_length: 200,
          nifty_above_sma: false,
          breadth_pct: null,
          breadth_min_pct: 40,
          breadth_available: false,
          breadth_coverage_pct: null,
          breadth_ma_length: 50,
          flags: ["breadth_unavailable", "regime_nifty_below_ma"],
          explanation: "Nifty below 200-DMA; breadth unavailable.",
        },
      })
    );
    render(<StockSignalCard symbol="TEST" exchange="NSE" />);
    expect(await screen.findByTestId("price-scale-warning")).toBeTruthy();
    expect(screen.getByTestId("price-scale-warning").textContent).toContain(
      "split/dividend-adjusted"
    );
    const regime = screen.getByTestId("regime-banner");
    expect(regime.textContent).toContain("new BUY blocked");
    expect(regime.textContent).toContain("Breadth unavailable");
    expect(regime.textContent).toContain("regime_nifty_below_ma");
    expect(screen.getByTestId("signal-flags").textContent).toContain("price_scale_mismatch");
    expect(screen.getByTestId("backtest-stats").textContent).toContain(
      "No backtest report available"
    );
    expect(screen.queryByTestId("backtest-sample-size")).toBeNull();
  });
});
