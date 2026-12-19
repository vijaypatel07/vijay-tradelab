export interface HelpEntry {
  /** Short popover heading (2–5 words). */
  title: string;
  /** Plain-language explanation shown in the popover. */
  summary: string;
  /** Optional formula or example shown in a monospace block. */
  formula?: string;
}

/**
 * Metric & concept explanations surfaced by "Beginner Explain Mode"
 * through the existing <ExplainBadge /> component.
 */
export const EXPLAIN_LIBRARY = {
  sharpe: {
    title: "Sharpe Ratio",
    summary:
      "Measures risk-adjusted return per unit of total volatility. Above 1.0 is decent; above 2.0 is strong.",
    formula: "(Mean Return - Risk-Free Rate) / Return Std Dev",
  },
  sortino: {
    title: "Sortino Ratio",
    summary:
      "Like Sharpe, but penalizes ONLY downside volatility (losses), ignoring upside swings.",
    formula: "(Mean Return - Target) / Downside Deviation",
  },
  profit_factor: {
    title: "Profit Factor",
    summary:
      "Gross profit from winning trades divided by gross loss from losing trades. Below 1.0 loses money; > 1.5 shows solid edge.",
    formula: "Sum(Winning Trades) / |Sum(Losing Trades)|",
  },
  expectancy: {
    title: "Trade Expectancy (₹)",
    summary:
      "Average net rupee profit or loss expected per trade after brokerage, STT, and slippage.",
    formula: "(Win% × Avg Win) - (Loss% × Avg Loss)",
  },
  max_drawdown: {
    title: "Max Drawdown",
    summary:
      "Worst peak-to-trough equity drop experienced. Shows the psychological and capital pain of a strategy.",
    formula: "Min((Equity_t - Peak_Equity) / Peak_Equity)",
  },
  look_ahead: {
    title: "Look-Ahead Bias Prevention",
    summary:
      "Signals computed on candle t execute strictly at candle t+1 Open—never peeking at future highs/lows or close prices.",
  },
  survivorship: {
    title: "Survivorship Bias Caveat",
    summary:
      "Testing only today's surviving NIFTY stocks ignores companies that later delisted or crashed, slightly inflating historical results.",
  },
  stt: {
    title: "STT & Indian Statutory Taxes",
    summary:
      "Securities Transaction Tax (0.1% CNC buy+sell, 0.025% MIS sell-only), NSE exchange fee, SEBI turnover fee, stamp duty, and 18% GST.",
  },
  cnc_mis: {
    title: "CNC (Delivery) vs MIS (Intraday)",
    summary:
      "CNC simulates multi-day investing (0 discount brokerage, higher STT). MIS simulates intraday trading (min ₹20 or 0.03% brokerage, lower STT).",
  },
  r_multiple: {
    title: "R-Multiple",
    summary:
      "Expresses profit or loss as a multiple of your initial planned risk (1R). A +2.5R win means you earned 2.5× your stop-loss risk.",
    formula: "Net P&L / Initial Planned Risk (₹)",
  },
  oos: {
    title: "Out-of-Sample (OOS) Split",
    summary:
      "First ~70% of bars are In-Sample; final ~30% are unseen Out-of-Sample bars to test whether a strategy holds up without overfitting.",
  },
  slippage: {
    title: "Slippage (bps)",
    summary:
      "Realistic bid-ask spread & market-impact cost (1 bps = 0.01%). Buys fill slightly higher and sells slightly lower than last price.",
  },
  idempotency: {
    title: "Idempotency Key",
    summary:
      "Unique client UUID attached to each order so double-clicks or network retries never duplicate your trade.",
  },
  daily_loss_guard: {
    title: "Daily Loss Risk Guard",
    summary:
      "Automatic circuit breaker warning when today's realized losses exceed your portfolio's daily % limit.",
  },
  rel_volume: {
    title: "Relative Volume (RVOL)",
    summary:
      "Current bar volume divided by 20-bar average volume. Above 1.5× indicates institutional participation.",
  },
  rsi: {
    title: "RSI (14)",
    summary:
      "Momentum oscillator (0–100). Below 30–35 often signals oversold conditions; above 70 indicates overbought stretch.",
  },
  ema: {
    title: "EMA 20 & EMA 50",
    summary:
      "Exponential Moving Averages reacting faster to recent prices. Price > EMA20 > EMA50 signals a structured uptrend.",
  },
  partial_fill: {
    title: "Partial Fill Simulator",
    summary:
      "Simulates illiquid or large orders filling only X% immediately while the remainder stays resting as a PARTIAL order.",
  },
  grounded_ai: {
    title: "Read-Only Grounded AI",
    summary:
      "Analyzes strictly your real PostgreSQL/SQLite order IDs, journal entries, and backtests—never inventing fake numbers or trading advice.",
  },
  net_equity: {
    title: "Total Net Equity",
    summary:
      "Your current Available Cash Balance plus live mark-to-market value of all open share holdings.",
    formula: "Net Equity = Cash Balance + Open Holdings Market Value",
  },
  realized_unrealized: {
    title: "Realized vs Unrealized P&L",
    summary:
      "Realized P&L is locked profit/loss from closed sells after statutory fees. Unrealized P&L fluctuates with CMP on open holdings.",
  },
} as const satisfies Record<string, HelpEntry>;

export type ExplainTopicKey = keyof typeof EXPLAIN_LIBRARY;

/**
 * Always-on contextual (?) help shown next to non-obvious buttons, fields,
 * settings, and indicators across the app.
 */
export const CONTEXTUAL_HELP_LIBRARY = {
  // ── Dashboard ──────────────────────────────────────────────────────────
  dash_portfolio_value: {
    title: "Holdings Market Value",
    summary:
      "Current market value of all open holdings in your active portfolio. Cash is tracked separately; the sub-line shows total cost at average buy prices and the number of holdings.",
  },
  dash_unrealized_pnl: {
    title: "Unrealized Profit & Loss",
    summary:
      "Paper profit or loss on open holdings from live prices versus average buy cost. It moves with quotes and is only locked in when you sell; the percentage is measured against cost.",
  },
  dash_breadth: {
    title: "Today's Breadth",
    summary:
      "Counts tracked holdings and watchlist stocks (up to 20 loaded) whose quotes are up versus down today. 'Holdings today' adds each holding's price change × quantity in rupees.",
  },
  dash_available_cash: {
    title: "Available Virtual Cash",
    summary:
      "Simulated cash available in the active portfolio to fund new paper orders. Open holdings are tracked separately under Portfolio Value.",
  },
  dash_universe_cap: {
    title: "Loaded Stock Universe",
    summary:
      "The dashboard loads at most 20 unique stocks — holdings first, then watchlist items — so anything beyond that cap is skipped. The first number reflects your active filters.",
  },
  dash_filters: {
    title: "Holdings & Movers Filters",
    summary:
      "Holdings narrows to stocks you own; Watchlist narrows to watchlist names (a stock in both appears once as a Holding). Gainers shows positive moves only, Losers negative moves only; flat stocks appear under Any move.",
  },
  dash_card_legend: {
    title: "Stock Card Anatomy",
    summary:
      "Each card shows the latest price and today's change, a 30-day close sparkline coloured by today's move, the 52-week low/high position bar, and the quote's freshness tier with its IST timestamp.",
  },
  dash_holding_breakdown: {
    title: "Your Holding Breakdown",
    summary:
      "Quantity held, average buy price, live value (last price × quantity), and unrealized P&L versus cost. These values exclude brokerage and other fees.",
  },
  dash_volume_units: {
    title: "Volume in Indian Units",
    summary:
      "Traded share volume from the quote. 1 L = 1,00,000 shares (lakh); 1 Cr = 1,00,00,000 shares (crore). Smaller counts appear as plain numbers.",
  },

  // ── Charts ─────────────────────────────────────────────────────────────
  chart_watchlist_add: {
    title: "Quick Add to Watchlist",
    summary:
      "Adds the current symbol to your first watchlist, or creates one called Chart Focus if you have none. A confirmation appears for 3 seconds and you stay on this chart.",
  },
  chart_trade_shortcut: {
    title: "Paper-Trade Shortcut",
    summary:
      "Opens the order ticket for this symbol and exchange with BUY or SELL pre-selected. Orders are simulated in your virtual portfolio — nothing is sent to a real broker.",
  },
  chart_day_range: {
    title: "Day Range Position",
    summary:
      "Shows where the last traded price sits between today's low and high; the dot reaches either end at the day's extreme. Falls back to the centre if the range is unavailable.",
  },
  chart_52w_range: {
    title: "52-Week Range Position",
    summary:
      "Shows where the last traded price sits between its 52-week low and high — useful for judging how stretched or beaten down the stock is. Centres if data is missing.",
  },
  chart_ma_chips: {
    title: "Moving-Average Chips",
    summary:
      "Latest moving-average levels from the newest candle of the selected timeframe: E20 and E50 are exponential averages that react faster; S200 is the 200-period simple average.",
  },
  chart_range_presets: {
    title: "Range Presets",
    summary:
      "Presets set both candle interval and history depth: 1D loads 90 five-minute bars, 1Y loads 260 daily bars, and MAX loads 240 monthly bars. The default preset follows your saved timeframe.",
  },
  chart_candle_timeframe: {
    title: "Candle Timeframe",
    summary:
      "Sets each candle's duration from 5m to 1M. Intraday views request 180 bars; daily uses 260, and weekly or monthly use 240. Choosing an interval clears the active range preset.",
  },
  chart_indicator_toggles: {
    title: "Indicator Toggles",
    summary:
      "Show or hide chart overlays — EMA/SMA averages, Bollinger Bands, and Volume. RSI(14) and MACD open extra panes whose zoom stays synced with the main chart.",
  },
  chart_saved_sr_lines: {
    title: "Saved S/R Lines",
    summary:
      "Click the chart to place a horizontal support/resistance line at that price; drawing mode ends after one click. Lines are saved per symbol in this browser (up to 12).",
  },
  chart_annotations: {
    title: "Chart Annotations",
    summary:
      "Candles show OHLC for the selected timeframe. Arrows mark your past BUY/SELL trades (click one for details); colored lines show active entry, planned stop-loss/target, and saved S/R levels.",
  },
  chart_active_holding: {
    title: "Active Holding Summary",
    summary:
      "Shows your open position in the active portfolio for the charted symbol: quantity, average entry price, holding duration, and live unrealized P&L.",
  },

  // ── Backtest ───────────────────────────────────────────────────────────
  backtest_strategy_template: {
    title: "Strategy Template",
    summary:
      "Each template is long-only and holds at most one position per symbol. Signals are evaluated at bar close and fill at the next bar's open; exits come from the opposite signal, stop-loss, or target.",
  },
  backtest_rsi_buy_threshold: {
    title: "RSI Buy Threshold",
    summary:
      "14-period RSI. A buy triggers when RSI climbs back above this level (default 35) after dipping below it. Exits occur at the RSI exit threshold (default 65), stop-loss, or target.",
  },
  backtest_timeframe: {
    title: "Bar Timeframe",
    summary:
      "Bar size used for signals and indicators. Indicator periods count bars, and Sharpe/Sortino are annualised for this timeframe (252 daily bars, 52 weekly, 12 monthly, or session bars for intraday).",
  },
  backtest_fee_profile: {
    title: "Fee & Charge Profile",
    summary:
      "NSE_CNC models delivery (₹0 brokerage, 0.1% STT both sides). NSE_MIS models intraday (lower of ₹20 or 0.03% brokerage, 0.025% sell-side STT). RAW applies zero statutory fees; slippage is separate.",
  },
  backtest_size_pct: {
    title: "Position Size %",
    summary:
      "Maximum budget per new entry as a share of current equity (default 20%, capped by available cash). Quantity is floor(budget ÷ next-bar fill price including slippage).",
  },
  backtest_stop_loss_pct: {
    title: "Stop-Loss %",
    summary:
      "Placed this % below the entry fill (default 3%). Checked intra-bar including the entry bar; if a bar touches both stop and target, the stop-loss is assumed to trigger first.",
  },
  backtest_slippage_bps: {
    title: "Slippage (bps)",
    summary:
      "Adverse price impact applied to both entry and exit (1 bp = 0.01%; default 5 bps). Buys fill higher and sells fill lower by this amount.",
  },
  backtest_run: {
    title: "Run Backtest",
    summary:
      "Fetches history for up to 15 symbols, simulates every trade with fees and slippage, and saves the completed run to your account as the new Run A.",
  },
  backtest_compare_runs: {
    title: "Compare Saved Runs",
    summary:
      "Overlays a second saved run in blue on the equity curve and opens an A vs B table where Delta = Run A − Run B. Saved runs are stored per account, newest first.",
  },
  backtest_total_costs: {
    title: "Total Trading Costs",
    summary:
      "Brokerage, STT, exchange and SEBI fees, stamp duty, and GST across all closed trades. Slippage is not included here because it is already baked into fill prices.",
  },
  backtest_regime: {
    title: "Market Regime Labels",
    summary:
      "Each trade is bucketed using the signal bar's close versus its SMA50: BULL when close is above a rising SMA50, BEAR when below a falling SMA50, otherwise SIDEWAYS.",
  },
  backtest_r_multiple: {
    title: "R-Multiple",
    summary:
      "Net P&L divided by planned risk: (entry fill − stop-loss) × quantity. A +2.00R trade earned twice the rupees risked; costs are deducted from net P&L.",
  },
  backtest_exit_reasons: {
    title: "Exit Reasons",
    summary:
      "Why the trade closed: SIGNAL_EXIT (opposite strategy signal), STOP_LOSS, TARGET, or END_OF_BACKTEST (forced close at the final bar's close).",
  },
  backtest_export_csv: {
    title: "Export Trades CSV",
    summary:
      "Downloads every trade matching the current split filter (not just the 120 rows shown), including entry/exit prices, costs, net P&L, R-multiple, split, regime, and exit reason.",
  },

  // ── Analytics ──────────────────────────────────────────────────────────
  analytics_export_csv: {
    title: "Export Metrics CSV",
    summary:
      "Downloads a two-column Metric/Value CSV of this analytics snapshot, including final equity and separate win/loss counts. The filename includes the active portfolio name.",
  },
  analytics_print_tear_sheet: {
    title: "Print Tear Sheet",
    summary:
      "Opens the browser print dialog styled as a tear sheet: navigation, action buttons, and AI controls are hidden and panels print white. Paper size and margins come from your browser.",
  },
  analytics_loss_streak_fees: {
    title: "Loss Streak & Fees",
    summary:
      "Current and longest run of consecutive losing closed SELL trades since creation or last reset; breakeven resets the streak. Fees sum charges paid on every execution, buys and sells.",
  },
  analytics_equity_curve: {
    title: "Equity Progression Chart",
    summary:
      "Total portfolio value (cash plus holdings at last price) after each execution, cash flow, and live mark. Deposits and withdrawals step the line; Sharpe, Sortino, and max drawdown use cash-flow-neutral TWR.",
  },
  analytics_sector_guard: {
    title: "Sector Concentration Guard",
    summary:
      "Open holdings' market value per sector as a % of net equity, compared with this portfolio's Sector Cap (default 35%). Amber 'Over Cap' rows raise advisory warnings but never block a trade.",
  },
  analytics_strategy_attribution: {
    title: "Strategy Attribution",
    summary:
      "Groups closed SELL exits by the strategy attached to their order (sells inherit the BUY's strategy or linked journal). Untagged exits show as Unassigned; P&L is net of charges.",
  },
  analytics_mistake_cost: {
    title: "Mistake Cost Breakdown",
    summary:
      "Counts journal entries tagged with each mistake and sums their realized P&L (or the linked order's exit P&L). One trade can count under several tags; rows sort by total loss cost.",
  },
  analytics_stock_attribution: {
    title: "Stock-Wise Attribution",
    summary:
      "Groups closed SELL executions by stock: Exits counts sell fills, Win % is the share with positive net P&L after charges, and open positions stay out until sold.",
  },
  analytics_weekday_attribution: {
    title: "Weekday Exit Attribution",
    summary:
      "Groups closed SELL exits by weekday using Asia/Kolkata (IST) execution times. Each row shows exit count, win rate, and net P&L; open trades are excluded.",
  },
  analytics_diagnostics: {
    title: "Automated Diagnostics",
    summary:
      "Server-generated from your stored portfolio data: closed-exit win rate, realized P&L and fees, BUY orders without stop-losses, losing streaks of 3+, top mistake tags, and emotion P&L.",
  },
  analytics_ai_prompts: {
    title: "One-Click AI Prompts",
    summary:
      "Clicking a prompt sends that question to the Grounded AI assistant immediately for the active portfolio. Answers appear below, newest first, and clear on refresh or navigation.",
  },
  analytics_ai_ask: {
    title: "Ask Grounded AI",
    summary:
      "Ask a 3–500 character question about your trades, mistake costs, or journal habits. Replies are read-only, cite real order/journal IDs, and stay in this page's history until you refresh.",
  },
  analytics_grounded_mode: {
    title: "Grounded Answer Mode",
    summary:
      "GEMINI_GROUNDED_DB means Gemini phrased verified database facts; DETERMINISTIC_DB_ANALYZER means the built-in template answered instead. Both read only your portfolio data and cite real IDs.",
  },

  // ── Settings ───────────────────────────────────────────────────────────
  settings_session_mode: {
    title: "Account Session Mode",
    summary:
      "Your active login layer: SUPABASE (cloud email auth), LOCAL_ACCOUNT (local password account), or LOCAL_SANDBOX (no-password fallback). Each session keeps its own portfolios, orders, and saved settings.",
  },
  settings_export_backup: {
    title: "Export Full Backup",
    summary:
      "Downloads a JSON file with your profile, every portfolio's positions, orders, executions, ledger, and trade history, plus journal, strategies, watchlists, and alerts.",
  },
  settings_reset_defaults: {
    title: "Reset Workspace Defaults",
    summary:
      "Restores default theme, Explain mode, tab order, pinned tickers, density, panel layouts, and trading defaults. Your account, display name, and portfolios are not deleted.",
  },
  settings_explain_mode: {
    title: "Explain Mode",
    summary:
      "Toggles the beginner metric badges (like Sharpe, STT, RSI, and slippage) across the app. Contextual (?) help icons remain available either way. Saves to your account immediately.",
  },
  settings_preferred_market: {
    title: "Preferred Market",
    summary:
      "Sets the default exchange for stock search and the header benchmark: NSE tracks NIFTY 50, while BSE tracks SENSEX. With BOTH, search still lets you switch exchanges.",
  },
  settings_default_segment: {
    title: "Default Charge Profile",
    summary:
      "Fee model for paper trades: CNC delivery has ₹0 brokerage and 0.1% STT on both sides; MIS intraday uses 0.03% capped at ₹20 and 0.025% sell STT; RAW charges no statutory fees.",
  },
  settings_default_slippage: {
    title: "Default Slippage (bps)",
    summary:
      "Simulated price impact for paper fills: 1 bp = 0.01%, default 5, allowed 0–200. Buys fill slightly higher and sells slightly lower. Click Save to persist this value.",
  },
  settings_save_profile: {
    title: "Save Profile Settings",
    summary:
      "Persists Display Name and Default Slippage to your account. Every other selector on this page saves immediately when changed, so only these two fields wait for Save.",
  },
  settings_default_order_type: {
    title: "Default Order Type",
    summary:
      "Saved as your preferred order type in account settings. The Paper Trade ticket still starts on MARKET, so change the order type there when placing an order.",
  },
  settings_auto_refresh: {
    title: "Auto-Refresh Interval",
    summary:
      "Reloads the header benchmark (and alerts when enabled) every 15, 30, or 60 seconds; Manual Only stops this timer. The Trade Desk also refreshes its active quote and chart on this interval.",
  },
  settings_alerts_telemetry: {
    title: "Alerts Polling",
    summary:
      "When ON, the header notification bell re-polls alerts on each auto-refresh tick. OFF pauses background alert polling while quotes still refresh. No browser push notifications are sent.",
  },
  settings_pinned_tabs: {
    title: "Pinned Stock Tabs",
    summary:
      "Adds ticker shortcuts to the top navigation that open Paper Trading on that symbol. Up to 10 are saved to your account; symbols are uppercased and stripped to valid characters.",
  },
  settings_engine_runtime: {
    title: "Quant Engine Runtime",
    summary:
      "Health of the FastAPI quant backend: ok or degraded, database mode (PostgreSQL or local SQLite), auth mode, and active quote feed. Refresh Health re-checks it.",
  },
  settings_feed_priority: {
    title: "Market Data Provider",
    summary:
      "Quotes and candles use Angel One SmartAPI only. If Angel One is unconfigured or unavailable, the market-data request fails rather than falling back to another provider. CONFIGURED means all server credentials are present.",
  },
  settings_freshness_tiers: {
    title: "Freshness Tiers",
    summary:
      "LIVE = real-time broker quotes; DELAYED = a non-real-time free feed with some lag; EOD = end-of-day daily-candle data only. Cached data falls back to DELAYED (<24h) or EOD.",
  },
  settings_reset_portfolio: {
    title: "Reset Virtual Portfolio",
    summary:
      "Cancels open orders, clears open positions, and resets virtual cash to the new capital (or the current initial capital). Type RESET to confirm. Trade history, ledger, and journal are preserved.",
  },

  // ── Paper Trade Desk ───────────────────────────────────────────────────
  desk_order_type: {
    title: "Market vs Limit Order",
    summary:
      "MARKET fills immediately at the current quote with slippage. LIMIT fills if the quote is at your price or better; otherwise it stays OPEN until prices reach it and you run a resting-order check.",
  },
  desk_segment: {
    title: "Delivery vs Intraday",
    summary:
      "CNC is delivery (₹0 brokerage, 0.1% STT on buy and sell). MIS is intraday (0.03% brokerage capped at ₹20, 0.025% sell STT). The selector follows your active portfolio's charge profile until you change it.",
  },
  desk_max_qty: {
    title: "Max Affordable Shares",
    summary:
      "For BUY, sets the largest whole-share quantity your available cash can cover including estimated fees. For SELL, sets your full held quantity for the symbol.",
  },
  desk_risk_levels: {
    title: "Planned Stop-Loss & Target",
    summary:
      "Optional reference prices used for reward-to-risk and pre-trade checks, saved with the position and drawn on the chart once held. They do not auto-exit regular desk orders; stop-loss must sit below entry for BUY and target above.",
  },
  desk_rr_ratio: {
    title: "Reward-to-Risk Ratio",
    summary:
      "Reward per share divided by risk per share, using the limit price for LIMIT orders or the last price otherwise. Green means at least 1:2; 'Invalid' means stop-loss and target are on the wrong side.",
  },
  desk_fill_cap: {
    title: "Liquidity Fill Cap",
    summary:
      "Partial-fill simulator (1–100%, default 100). At 100% the full quantity fills; a lower cap fills that percentage now and leaves the rest PARTIAL for later resting checks. Cash and holdings are still validated on the full quantity.",
  },
  desk_freshness: {
    title: "Quote Freshness Badge",
    summary:
      "LIVE means real-time provider data, DELAYED means a lagged or cached quote, and EOD is end-of-day historical data. The source name beside the badge identifies the feed.",
  },
  desk_pin_stock: {
    title: "Pin Stock Tab",
    summary:
      "Adds this symbol to your pinned stock tabs in the top workspace strip and saves it to your profile (up to 10 symbols). Click again or use the tab's X to unpin.",
  },
  desk_watchlist_add: {
    title: "Quick Add to Watchlist",
    summary:
      "Adds this symbol and its NSE/BSE exchange to your first watchlist, creating 'Core Watchlist' if you have none. A brief confirmation appears under the company name.",
  },
  desk_range_presets: {
    title: "Chart Range Presets",
    summary:
      "Each preset sets both candle interval and history length: 1D loads 90 five-minute bars, 1Y loads 260 daily bars, 5Y loads 265 weekly bars, and MAX loads 240 monthly bars. Choosing a manual resolution clears the preset highlight.",
  },
  desk_sr_lines: {
    title: "Horizontal S/R Lines",
    summary:
      "Arm the tool, then click the chart to add a horizontal support/resistance line at that price. The tool disarms after one click; up to 12 lines per symbol are saved in this browser.",
  },
  desk_trigger_orders: {
    title: "Check Resting Orders",
    summary:
      "Checks OPEN and PARTIAL orders in this portfolio against current quotes and fills any whose limit, stop, or remaining partial quantity now qualifies. Auto-refresh does not run this check.",
  },

  // ── Holdings ───────────────────────────────────────────────────────────
  holdings_refresh_prices: {
    title: "Manual Price Refresh",
    summary:
      "Re-fetches the portfolio summary and revalues every open position at the latest quote from the active feed. Holdings do not poll automatically, so prices stay stale until you refresh.",
  },
  holdings_net_value: {
    title: "Net Portfolio Value",
    summary:
      "Cash balance plus live market value of all open holdings. The return % compares this against net contributed capital (initial capital + deposits − withdrawals), not only the starting amount.",
  },
  holdings_invested_value: {
    title: "Cost Basis of Holdings",
    summary:
      "Total quantity × average entry price for open positions, before buy-side brokerage and taxes. The count below shows how many positions make up this cost.",
  },
  holdings_value_cash: {
    title: "Holdings Value & Free Cash",
    summary:
      "Live mark-to-market value of open positions (quantity × current price). Available Cash is cash not locked by pending BUY orders: cash balance minus reserved amounts, floored at zero.",
  },
  holdings_unrealized: {
    title: "Unrealized vs Realized P&L",
    summary:
      "Unrealized gain/loss is open holdings' market value minus cost basis; '% on cost' divides it by invested cost. Realized Net is locked profit or loss from closed sells after charges since the latest reset.",
  },
  holdings_winners_losers: {
    title: "Winners and Losers Count",
    summary:
      "Counts open positions by the sign of unrealized rupee P&L; break-even positions count as winners. Best and Weak are the positions with the highest and lowest unrealized rupee P&L.",
  },
  holdings_weight_allocation: {
    title: "Stock Weight Allocation",
    summary:
      "Each position's market value as a share of total holdings value — not net equity. Cash, reserved funds, and pending orders are excluded from the denominator.",
  },
  holdings_sector_diversification: {
    title: "Sector Concentration",
    summary:
      "Groups open holdings' market value by each stock's sector and shows each sector's share of total holdings value. Cash is excluded, so percentages sum to 100% of equities.",
  },
  holdings_thesis_cards: {
    title: "Thesis Card View",
    summary:
      "Cards show your entry thesis, linked strategy, planned stop-loss/target, and holding-goal progress. The view choice is not saved and resets to Positions Table on reload.",
  },
  holdings_cmp: {
    title: "Current Market Price",
    summary:
      "Latest price from the active quote provider. The LIVE, DELAYED, or EOD badge shows feed freshness; if a quote is unavailable, the position falls back to entry price marked EOD.",
  },
  holdings_holding_period: {
    title: "Holding Period Goal",
    summary:
      "Days held since the position opened, counted in IST calendar days. When an intended holding period is set, the bar tracks progress toward months × 30 days, capped at 100%.",
  },
  holdings_actions: {
    title: "Sell vs Exit",
    summary:
      "Sell opens the Trade Desk with this stock, exchange, and segment pre-selected on the SELL side — nothing executes until you place the order. Exit asks for confirmation, then immediately places a full-quantity SELL market order and books realized P&L after charges.",
  },
  // ── Trade History ──────────────────────────────────────────────────────
  history_export_csv: {
    title: "CSV Ledger Export",
    summary:
      "Downloads a 22-column CSV of every trade matching the current filters and sort, including entry/exit prices, charges, realized net P&L, feed provenance, and simulation tag. The selected tab does not change the export.",
  },
  history_print_report: {
    title: "Print-Friendly Report",
    summary:
      "Opens your browser's print dialog. Print styling hides header actions, the filter bar, and tabs, leaving the KPI totals and whichever table tab is currently open.",
  },
  history_net_realized: {
    title: "Net Realized P&L",
    summary:
      "Sum of realized net P&L after charges across trades matching your filters. The overall return % divides that by the cost basis of sold quantities, not by deposits.",
  },
  history_gross_profits: {
    title: "Winning Exits Total",
    summary:
      "Sum of realized net P&L from profitable SELL exits only, after charges. Break-even exits are excluded and appear in neither profits nor losses.",
  },
  history_total_losses: {
    title: "Losing Exits Total",
    summary:
      "Absolute sum of realized net losses from losing SELL exits after charges. Break-even exits are excluded and counted in neither column.",
  },
  history_win_rate: {
    title: "Win Rate on Closed Sells",
    summary:
      "Winning SELL exits divided by all closed SELL exits; break-even exits lower the rate. The subline shows closed exits out of all filtered fills.",
  },
  history_avg_hold_fees: {
    title: "Average Hold and Fees",
    summary:
      "Average IST calendar days between first lot open and sell across closed exits. Fees sums charges on every filtered execution, including BUY entries.",
  },
  history_views: {
    title: "History Views",
    summary:
      "Closed lists only SELL exits with matched entry cost and holding period. All shows every BUY and SELL fill; Monthly and Yearly group executions by IST calendar period.",
  },
  history_entry_price: {
    title: "Matched Entry Cost",
    summary:
      "For SELL rows, entry price is the average cost of shares held at sale time, and holding days count from when the lot first opened. Partial sells keep the original open date.",
  },
  history_charges: {
    title: "Statutory Charges",
    summary:
      "Brokerage, STT, exchange and SEBI fees, stamp duty, and GST applied to that fill under its segment's charge profile. Net P&L and % return are computed after these charges.",
  },
  history_provenance: {
    title: "Feed Provenance",
    summary:
      "Shows which quote feed and freshness tier (LIVE, DELAYED, or EOD) priced each execution. Hover the badge for the exact feed name and tier.",
  },
  history_turnover: {
    title: "Period Turnover",
    summary:
      "Total traded value for the period: quantity × execution price summed over both BUY and SELL fills, before charges or netting.",
  },

  // ── Journal & Playbook ─────────────────────────────────────────────────
  journal_net_pnl: {
    title: "Logged Net P&L",
    summary:
      "Sum of recorded net P&L across the currently filtered journal entries; entries without a P&L count as ₹0. It reflects what was logged, not live portfolio value.",
  },
  journal_avg_conviction: {
    title: "Average Conviction",
    summary:
      "Average 1–5 conviction score across filtered entries; entries without a rating default to 3. Higher values show setups you rated with more confidence.",
  },
  journal_dominant_emotion: {
    title: "Dominant Emotion",
    summary:
      "The most frequently logged emotional state among filtered entries. Ties show the first emotion that reached the top count.",
  },
  journal_export_csv: {
    title: "Export Journal CSV",
    summary:
      "Downloads the currently filtered journal entries as CSV, including symbol, side, strategy, entry/exit price, R-multiple, net P&L, conviction, emotion, mistake tags, thesis, and reflection.",
  },
  journal_views: {
    title: "List vs Calendar View",
    summary:
      "List shows entries in a table with quick Reflect access. Calendar plots daily logged P&L by IST date; click an active date to inspect that day's entries.",
  },
  journal_manual_entry: {
    title: "Log Manual Journal Entry",
    summary:
      "Log a standalone entry with optional prices, P&L, emotion, conviction, horizon, and thesis. It is saved to the active portfolio's journal and does not place a paper order.",
  },
  journal_conviction: {
    title: "Conviction Rating",
    summary:
      "Rate your confidence in the setup from 1 to 5 stars. The score feeds the journal's average conviction and behavioral analytics.",
  },
  journal_emotion: {
    title: "Emotional State",
    summary:
      "Record how you felt around the trade. Tags like FOMO, FEARFUL, or REVENGE help Analytics show which emotional states lose money.",
  },
  journal_horizon: {
    title: "Horizon (Months)",
    summary:
      "Your intended holding period in months. Saved with the entry and used to show holding-goal progress on Holdings; leave blank to clear the target.",
  },
  journal_mistake_tags: {
    title: "Mistake / Execution Tags",
    summary:
      "Tags classify execution quality. They appear in journal filters and feed the Behavioral Mistake Cost Breakdown on Analytics; one trade can carry several tags.",
  },
  journal_screenshot_metadata: {
    title: "Chart Screenshot Metadata",
    summary:
      "Attach chart screenshot references to a journal entry. With Supabase configured you can upload an image to Storage; otherwise paste an object key or image reference. Click Save Reflection to link them.",
  },
  journal_save_reflection: {
    title: "Save Reflection",
    summary:
      "Saves thesis edits, psychology, tags, and attachments back to this journal entry. Trade executions and P&L are not changed here.",
  },
  journal_playbook_rr: {
    title: "Target R:R",
    summary:
      "Target reward-to-risk multiple for this playbook (0.5–20, default 2.0). It appears on the playbook card as a reference and does not enforce exits.",
  },
  journal_playbook_rules: {
    title: "Entry / Stop / Exit Rules",
    summary:
      "Write the checklist you follow for this setup — entry conditions, stop-loss placement, and exit or trailing rules. Saved with the playbook as your reference.",
  },

  // ── Scanner & Alerts ───────────────────────────────────────────────────
  scanner_presets: {
    title: "Scanner Presets",
    summary:
      "Quick filter presets: RSI < 35 Bounce, EMA20 + RVOL ≥ 1.2×, MACD Bullish, or Clear. Presets only change the condition fields; click Run Scanner to apply them.",
  },
  scanner_universe: {
    title: "NSE Universe Symbols",
    summary:
      "Tickers to scan, separated by commas or spaces. Only the symbols listed here are evaluated; the default includes 12 liquid NSE stocks.",
  },
  scanner_timeframe: {
    title: "Scan Timeframe",
    summary:
      "Candle size used to compute RSI, EMA20/50, RVOL, and MACD. Weekly and monthly bars are resampled from daily history; intraday timeframes need an intraday data feed.",
  },
  scanner_rsi_above: {
    title: "RSI Above Filter",
    summary:
      "Keeps stocks whose 14-period RSI is at or above this value. Leave blank to skip; combine with RSI Below to define a band.",
  },
  scanner_macd: {
    title: "MACD Bullish Filter",
    summary:
      "Keep only stocks where MACD is bullish — a bullish cross or a positive histogram — on the selected timeframe.",
  },
  scanner_results: {
    title: "Scanner Results",
    summary:
      "Stocks that pass every active filter. RSI, EMA, RVOL, and MACD are computed on the selected timeframe from the latest candles, and Feed shows how fresh each quote is.",
  },
  scanner_alerts_check: {
    title: "Check Alerts Now",
    summary:
      "Evaluates all your alerts against the latest price or 14-period RSI, marks met conditions as TRIGGERED, and updates the header bell. Alerts never place orders.",
  },
  scanner_alert_condition: {
    title: "Alert Condition",
    summary:
      "Price >= / <= compares last traded price; RSI <= / >= compares 14-period RSI. Enter the threshold in rupees for price alerts or RSI points for RSI alerts.",
  },
  scanner_watchlist_add: {
    title: "Scanner Watchlist",
    summary:
      "Add tickers with an optional note to a watchlist stored on your account. Click any ticker to open it on the Trade Desk.",
  },

  // ── Markets ────────────────────────────────────────────────────────────
  markets_session_status: {
    title: "NSE Session Status",
    summary:
      "NSE equity hours are 09:15–15:30 IST, Monday–Friday, with a pre-open window from 09:00. Outside market hours, the last available price is shown.",
  },
  markets_indices: {
    title: "Benchmark Indices",
    summary:
      "Benchmark and sector index snapshots. Click any card to open that index on the Trade Desk; the freshness badge shows whether its price is live, delayed, or end-of-day.",
  },
  markets_movers: {
    title: "Liquid NIFTY Movers",
    summary:
      "Liquid NIFTY movers from the market overview feed, split into up to six gainers and six decliners. Click a row to open it on the Trade Desk.",
  },
  markets_sector_explorer: {
    title: "Sector Explorer",
    summary:
      "Pick a sector to load matching NSE catalog stocks and batch quotes. Click Chart & Trade to open that stock on the Trade Desk.",
  },

  // ── Watchlists ─────────────────────────────────────────────────────────
  watchlist_create: {
    title: "Create Watchlist",
    summary:
      "Create a named watchlist saved to your account. Use lists to organize candidates; the Dashboard loads up to 20 holdings and watchlist stocks combined.",
  },
  watchlist_sort: {
    title: "Watchlist Sort",
    summary:
      "Changes the display order only. Choose Manual order to unlock the up/down arrows; custom sorts leave the saved order untouched.",
  },
  watchlist_add_symbol: {
    title: "Add to Watchlist",
    summary:
      "Search any NSE/BSE stock and select it to add it to the active watchlist. If you have no watchlist yet, one named Positional Focus is created automatically.",
  },
  watchlist_feed_column: {
    title: "Feed Freshness",
    summary:
      "How fresh the displayed price is: LIVE, DELAYED, or EOD. Hover the badge to see the exact data source.",
  },

  // ── Global App Shell ───────────────────────────────────────────────────
  shell_customize_tabs: {
    title: "Customize Workspace",
    summary:
      "Choose top tabs, sidebar, or both; show or hide modules; drag tabs to reorder; or reset the layout. Changes save to your account.",
  },
  shell_workspace_layout: {
    title: "Workspace Layout",
    summary:
      "Per-user layout controls: pick where tabs dock, toggle module visibility (Settings always stays visible), and drag tabs in the strip to reorder. Every change saves automatically.",
  },

  // ── Portfolio & Account Dialogs ────────────────────────────────────────
  portfolio_initial_capital: {
    title: "Initial Capital",
    summary:
      "Virtual starting cash for this portfolio, between ₹1,000 and ₹100 Cr. You can add or withdraw virtual funds or reset capital later.",
  },
  portfolio_exchange: {
    title: "Home Exchange",
    summary:
      "Sets the portfolio's home exchange label (NSE or BSE). You can still search and trade stocks from either exchange.",
  },
  portfolio_max_risk_trade: {
    title: "Max Risk per Trade",
    summary:
      "Advisory guardrail (0.1–25% of equity): flags a trade when its planned loss — entry to stop-loss, including costs — exceeds this share of portfolio equity.",
  },
  portfolio_daily_loss_cap: {
    title: "Daily Loss Cap",
    summary:
      "Circuit-breaker threshold (0.5–50% of equity): when today's realized losses reach this level, risk checks warn you to pause new risk.",
  },
  portfolio_sector_cap: {
    title: "Sector Exposure Cap",
    summary:
      "Advisory concentration limit (5–100% of equity): warns when a single sector's holdings exceed this share. Shown in Analytics and order risk checks; it does not block orders.",
  },
  auth_account_modes: {
    title: "Account Modes",
    summary:
      "Create a new isolated local account with its own password, virtual cash, orders, and layout — or sign in to an existing one. Cloud deployments use Supabase email auth.",
  },
  auth_starter_capital: {
    title: "Starter Capital",
    summary:
      "Virtual starting cash for the new account's first portfolio. You can adjust it later with deposits, withdrawals, or a portfolio reset.",
  },
  auth_local_security: {
    title: "Local Account Isolation",
    summary:
      "Local account passwords are salted and hashed with PBKDF2 before storage. Each account's portfolios, journal, and saved settings stay isolated from other users.",
  },

  // ── AI Stock Analyst (Chart page) ──────────────────────────────────────
  ai_analyst_panel: {
    title: "AI Stock Analyst",
    summary:
      "Analyses the charted stock's daily technicals, Yahoo Finance fundamentals, free news headlines and mood proxies, then gives two separate suggestions: Swing (3–15 trading days) and Positional (3–12 months). Educational research only.",
  },
  ai_analyst_run: {
    title: "Run AI Analysis",
    summary:
      "Fetches 300 daily candles, fundamentals and recent news for the selected stock. The first run can take 5–15 seconds; results are cached briefly. Switch symbol or exchange to clear the report.",
  },
  ai_verdict_scale: {
    title: "Buy / Wait / Avoid Verdicts",
    summary:
      "Each horizon is scored 0–100 from available factors. 70+ = Favorable to BUY; 40–69 = WAIT (not a clean buy yet); below 40 = NOT favorable. Overbought RSI, severe negative news or a bearish long-term trend can cap the verdict.",
  },
  ai_mood_proxies: {
    title: "News & Internet Mood Proxy",
    summary:
      "Internet Mood = recency-weighted free headline sentiment (60%) + a retail participation proxy from volume and momentum (40%). Social media is not scraped. Stock Mood = price/volume behaviour (momentum, up-day breadth, drawdown).",
  },
  ai_news_sentiment: {
    title: "Headline Sentiment",
    summary:
      "Headlines come from Yahoo Finance news and Google News RSS for Indian stocks. A deterministic finance lexicon labels each headline BULLISH, BEARISH or NEUTRAL; recent headlines carry more weight. Links open the original article.",
  },
  ai_fundamentals: {
    title: "Fundamentals Snapshot",
    summary:
      "Valuation (P/E, P/B), profitability (ROE, margins), growth, leverage and analyst consensus from Yahoo Finance. Missing metrics show a dash and lower confidence — values are never estimated or invented.",
  },
  ai_analysis_mode: {
    title: "Deterministic vs Gemini Mode",
    summary:
      "Scores, verdicts and entry/stop/target levels are always computed by the deterministic rule engine. If GEMINI_API_KEY is configured, Gemini only rewrites the short narrative from those verified numbers; failures fall back automatically.",
  },
} as const satisfies Record<string, HelpEntry>;

export const HELP_LIBRARY = {
  ...EXPLAIN_LIBRARY,
  ...CONTEXTUAL_HELP_LIBRARY,
} as const satisfies Record<string, HelpEntry>;

export type HelpTopicKey = keyof typeof HELP_LIBRARY;

export function getHelpEntry(topic: HelpTopicKey): HelpEntry {
  return HELP_LIBRARY[topic];
}
