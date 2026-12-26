/**
 * Strict TypeScript API contracts aligned 1:1 with FastAPI Pydantic schemas in
 * `services/quant/app/schemas/` (`common.py`, `market.py`, `trading.py`, `backtest.py`, `journal.py`).
 *
 * Python `Decimal` values serialize cleanly as string or number at the JSON boundary.
 */

export type DecimalValue = number | string;

export type Exchange = "NSE" | "BSE";
export type Segment = "CNC" | "MIS" | "RAW";
export type ChargeProfile = "NSE_CNC" | "NSE_MIS" | "RAW";
export type OrderSide = "BUY" | "SELL";
export type OrderType = "MARKET" | "LIMIT" | "STOP" | "STOP_LIMIT";
export type OrderStatus = "OPEN" | "PARTIAL" | "FILLED" | "CANCELLED" | "REJECTED";
export type OrderMode = "REGULAR" | "BRACKET" | "COVER";
export type OrderValidity = "DAY" | "GTC" | "IOC";
export type FreshnessTier = "LIVE" | "DELAYED" | "EOD_HISTORICAL";
export type EmotionalState =
  | "CALM"
  | "CONFIDENT"
  | "FOMO"
  | "FEARFUL"
  | "REVENGE"
  | "HESITANT";

export type StrategyCategory =
  | "INTRADAY"
  | "SWING"
  | "POSITIONAL"
  | "MEAN_REVERSION"
  | "MOMENTUM";

export type StrategyTemplate =
  | "EMA_CROSS"
  | "SMA_CROSS"
  | "RSI_MEAN_REVERSION"
  | "MACD_TREND"
  | "BREAKOUT_20D"
  | "BOLLINGER_MEAN_REVERSION";

export type AlertCondition = "ABOVE" | "BELOW" | "RSI_BELOW" | "RSI_ABOVE";

export interface HealthStatus {
  status: string;
  db_mode: string;
  db_healthy?: boolean;
  latency_ms?: number | null;
  auth_mode: string;
  active_quote_provider: string;
  available_providers: string[];
  timestamp: string;
  disclaimer: string;
}

export interface ChargeBreakdownModel {
  brokerage: DecimalValue;
  stt: DecimalValue;
  exchange_fee: DecimalValue;
  sebi_fee: DecimalValue;
  stamp_duty: DecimalValue;
  gst: DecimalValue;
  slippage_cost: DecimalValue;
  total: DecimalValue;
  charge_profile: ChargeProfile;
  explanation?: string | null;
}

// --- Market Data (`market.py`) ---

export interface QuoteSnapshot {
  symbol: string;
  exchange: Exchange;
  company_name: string;
  sector: string;
  last_price: DecimalValue;
  prev_close: DecimalValue;
  change: DecimalValue;
  change_pct: DecimalValue;
  day_open: DecimalValue;
  day_high: DecimalValue;
  day_low: DecimalValue;
  volume: number;
  week52_high?: DecimalValue | null;
  week52_low?: DecimalValue | null;
  bid_price?: DecimalValue | null;
  ask_price?: DecimalValue | null;
  upper_circuit?: DecimalValue | null;
  lower_circuit?: DecimalValue | null;
  source: string;
  freshness_tier: FreshnessTier;
  quote_ts: string;
  cached: boolean;
}

export interface DepthLevel {
  price: DecimalValue;
  quantity: number;
  orders: number;
}

export interface MarketDepthResponse {
  symbol: string;
  exchange: Exchange;
  last_price: DecimalValue;
  best_bid: DecimalValue;
  best_ask: DecimalValue;
  spread: DecimalValue;
  spread_pct: DecimalValue;
  total_bid_qty: number;
  total_ask_qty: number;
  upper_circuit: DecimalValue;
  lower_circuit: DecimalValue;
  bids: DepthLevel[];
  asks: DepthLevel[];
  depth_mode: string;
  source: string;
  freshness_tier: FreshnessTier;
  quote_ts: string;
  disclaimer: string;
}

export interface CandleBar {
  ts: string;
  open: DecimalValue;
  high: DecimalValue;
  low: DecimalValue;
  close: DecimalValue;
  volume: number;
}

export interface IndicatorPoint {
  ts: string;
  ema20?: DecimalValue | null;
  ema50?: DecimalValue | null;
  ema100?: DecimalValue | null;
  ema200?: DecimalValue | null;
  sma20?: DecimalValue | null;
  sma50?: DecimalValue | null;
  sma200?: DecimalValue | null;
  bb_upper?: DecimalValue | null;
  bb_middle?: DecimalValue | null;
  bb_lower?: DecimalValue | null;
  vwap?: DecimalValue | null;
  supertrend?: DecimalValue | null;
  supertrend_dir?: number | null;
  rsi14?: DecimalValue | null;
  macd?: DecimalValue | null;
  macd_signal?: DecimalValue | null;
  macd_hist?: DecimalValue | null;
}

export interface CandleSeriesResponse {
  symbol: string;
  exchange: Exchange;
  timeframe: string;
  source: string;
  freshness_tier: FreshnessTier;
  market_status?: string | null;
  last_updated?: string | null;
  bars: CandleBar[];
  indicators: IndicatorPoint[];
}

export interface SymbolSearchItem {
  symbol: string;
  exchange: Exchange;
  company_name: string;
  sector: string;
  index_universe?: string | null;
  last_price?: DecimalValue | null;
  change_pct?: DecimalValue | null;
  freshness_tier?: FreshnessTier | null;
}

export interface MarketStatusInfo {
  exchange: Exchange;
  status: "OPEN" | "PRE_OPEN" | "POST_CLOSE" | "CLOSED" | string;
  is_open: boolean;
  reason: string;
  ist_time: string;
  session_window: string;
}

export interface MarketIndexSnapshot {
  symbol: string;
  name: string;
  exchange: Exchange;
  last_price?: DecimalValue | null;
  prev_close?: DecimalValue | null;
  change?: DecimalValue | null;
  change_pct?: DecimalValue | null;
  source: string;
  freshness_tier?: FreshnessTier | null;
  quote_ts?: string | null;
  available: boolean;
  error?: string | null;
}

export interface MarketOverviewResponse {
  market_status: MarketStatusInfo;
  indices: MarketIndexSnapshot[];
  movers: QuoteSnapshot[];
  generated_at: string;
}

export interface ProviderHealthItem {
  provider_id: string;
  label: string;
  tier: FreshnessTier;
  configured: boolean;
  cost_label: string;
  notes: string;
}

export interface ScannerRequest {
  symbols?: string[];
  exchange?: Exchange;
  timeframe?: string;
  rsi_below?: DecimalValue | null;
  rsi_above?: DecimalValue | null;
  above_ema20?: boolean | null;
  min_rel_volume?: DecimalValue | null;
  macd_bullish_only?: boolean;
}

export interface ScannerHit {
  symbol: string;
  exchange?: Exchange;
  company_name: string;
  sector: string;
  last_price: DecimalValue;
  change_pct: DecimalValue;
  rsi14?: DecimalValue | null;
  ema20?: DecimalValue | null;
  ema50?: DecimalValue | null;
  rel_volume?: DecimalValue | null;
  macd_signal_state: string;
  trend_label: string;
  source: string;
  freshness_tier: FreshnessTier;
  as_of: string;
}

// --- Trading, Portfolio & Ledger (`trading.py`) ---

export interface PortfolioCreateRequest {
  name: string;
  market?: Exchange;
  initial_capital: DecimalValue;
  charge_profile?: ChargeProfile;
  max_trade_risk_pct?: DecimalValue;
  daily_loss_limit_pct?: DecimalValue;
  max_sector_exposure_pct?: DecimalValue;
}

export interface PortfolioSummary {
  id: string;
  name: string;
  market: Exchange;
  currency: string;
  charge_profile: ChargeProfile;
  initial_capital: DecimalValue;
  cash_balance: DecimalValue;
  reserved_cash?: DecimalValue;
  available_cash?: DecimalValue;
  invested_cost: DecimalValue;
  market_value: DecimalValue;
  unrealized_pnl: DecimalValue;
  realized_pnl: DecimalValue;
  total_fees_paid: DecimalValue;
  net_equity: DecimalValue;
  net_return_pct: DecimalValue;
  today_realized_pnl: DecimalValue;
  daily_loss_limit_pct: DecimalValue;
  daily_loss_breached: boolean;
  max_trade_risk_pct: DecimalValue;
  max_sector_exposure_pct: DecimalValue;
  created_at: string;
}

export interface FundsAdjustmentRequest {
  entry_type: "DEPOSIT" | "WITHDRAW";
  amount: DecimalValue;
  note?: string;
}

export interface FundsLedgerItem {
  id: string;
  portfolio_id: string;
  entry_type: string;
  amount: DecimalValue;
  balance_after: DecimalValue;
  note: string;
  created_at: string;
}

export interface OrderPreviewRequest {
  portfolio_id: string;
  symbol: string;
  exchange?: Exchange;
  segment?: Segment;
  side: OrderSide;
  order_type?: OrderType;
  quantity: DecimalValue;
  limit_price?: DecimalValue | null;
  stop_price?: DecimalValue | null;
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
  slippage_bps?: DecimalValue;
  order_mode?: OrderMode;
  validity?: OrderValidity;
}

export interface OrderModifyRequest {
  quantity?: DecimalValue | null;
  limit_price?: DecimalValue | null;
  stop_price?: DecimalValue | null;
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
}

export interface PositionUpdateRequest {
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
  intended_holding_months?: number | null;
  investment_thesis?: string | null;
  strategy_id?: string | null;
}

export interface OrderPreviewResponse {
  symbol: string;
  reference_price: DecimalValue;
  estimated_fill_price: DecimalValue;
  gross_value: DecimalValue;
  charges: ChargeBreakdownModel;
  net_cash_impact: DecimalValue;
  risk_amount_inr?: DecimalValue | null;
  risk_pct_of_equity?: DecimalValue | null;
  reward_risk_ratio?: DecimalValue | null;
  warnings: string[];
  can_execute: boolean;
  data_source: string;
  data_freshness: FreshnessTier;
}

export interface OrderPlaceRequest extends OrderPreviewRequest {
  idempotency_key: string;
  max_fill_pct?: DecimalValue;
  strategy_id?: string | null;
  thesis?: string;
  entry_reason?: string;
  exit_reason?: string;
  risk_factors?: string;
  market_conditions?: string;
  intended_holding_months?: number | null;
  conviction?: number;
  emotional_state?: EmotionalState;
  mistake_tags?: string[];
}

export interface ExecutionRecord {
  id: string;
  order_id: string;
  symbol: string;
  side: OrderSide;
  fill_qty: DecimalValue;
  reference_price: DecimalValue;
  fill_price: DecimalValue;
  slippage_cost: DecimalValue;
  total_charges: DecimalValue;
  realized_gross_pnl: DecimalValue;
  realized_net_pnl: DecimalValue;
  data_source: string;
  data_freshness: FreshnessTier;
  executed_at: string;
}

export interface OrderRecord {
  id: string;
  portfolio_id: string;
  strategy_id?: string | null;
  idempotency_key: string;
  symbol: string;
  exchange: Exchange;
  segment: Segment;
  side: OrderSide;
  order_type: OrderType;
  quantity: DecimalValue;
  filled_quantity: DecimalValue;
  limit_price?: DecimalValue | null;
  stop_price?: DecimalValue | null;
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
  intended_holding_months?: number | null;
  slippage_bps?: DecimalValue;
  max_fill_pct?: DecimalValue;
  triggered?: boolean;
  validity?: OrderValidity;
  order_mode?: OrderMode;
  status: OrderStatus;
  rejection_reason: string;
  data_source: string;
  data_freshness: FreshnessTier;
  created_at: string;
  updated_at?: string | null;
  executions: ExecutionRecord[];
}

export interface PositionView {
  id: string;
  portfolio_id: string;
  symbol: string;
  company_name?: string;
  exchange: Exchange;
  segment: Segment;
  sector: string;
  quantity: DecimalValue;
  avg_entry_price: DecimalValue;
  open_buy_fees: DecimalValue;
  current_price: DecimalValue;
  market_value: DecimalValue;
  unrealized_pnl: DecimalValue;
  unrealized_pct: DecimalValue;
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
  opened_at?: string | null;
  days_held?: number;
  intended_holding_months?: number | null;
  investment_thesis?: string;
  strategy_id?: string | null;
  strategy_name?: string | null;
  data_source: string;
  data_freshness: FreshnessTier;
}

export interface PortfolioWorkspaceResponse {
  summary: PortfolioSummary;
  positions: PositionView[];
  orders: OrderRecord[];
  ledger: FundsLedgerItem[];
  risk_warnings: string[];
}

export interface TradeHistoryItem {
  trade_id: string;
  order_id: string;
  portfolio_id: string;
  stock_name: string;
  symbol: string;
  exchange: Exchange;
  segment: Segment;
  side: OrderSide;
  order_type: OrderType;
  quantity: DecimalValue;
  execution_price: DecimalValue;
  reference_price: DecimalValue;
  entry_price?: DecimalValue | null;
  exit_price?: DecimalValue | null;
  invested_value?: DecimalValue;
  exit_value?: DecimalValue;
  slippage_cost: DecimalValue;
  charges: DecimalValue;
  realized_gross_pnl: DecimalValue;
  realized_net_pnl: DecimalValue;
  pnl_pct?: DecimalValue | null;
  entry_at?: string | null;
  holding_days?: number | null;
  holding_period_label?: string;
  strategy_id?: string | null;
  strategy_name?: string | null;
  journal_id?: string | null;
  notes?: string;
  intended_holding_months?: number | null;
  data_source: string;
  data_freshness: FreshnessTier;
  simulation_label: string;
  executed_at: string;
}

export interface PeriodPnlSummary {
  period: string;
  trades: number;
  buy_trades: number;
  sell_trades: number;
  winning_exits: number;
  losing_exits: number;
  total_turnover: DecimalValue;
  total_charges: DecimalValue;
  realized_net_pnl: DecimalValue;
}

export interface TradeHistoryResponse {
  portfolio_id: string;
  total_count: number;
  closed_trades_count?: number;
  winning_trades_count?: number;
  losing_trades_count?: number;
  win_rate_pct?: DecimalValue;
  avg_holding_days?: DecimalValue;
  total_gain_inr?: DecimalValue;
  total_loss_inr?: DecimalValue;
  total_realized_pnl: DecimalValue;
  overall_return_pct?: DecimalValue;
  total_charges: DecimalValue;
  trades: TradeHistoryItem[];
  monthly_summaries: PeriodPnlSummary[];
  yearly_summaries: PeriodPnlSummary[];
}

export interface PortfolioResetRequest {
  confirm_text: string;
  new_initial_capital?: DecimalValue | null;
  clear_open_positions?: boolean;
}

export interface PortfolioResetResponse {
  portfolio: PortfolioSummary;
  archived_positions: number;
  cancelled_orders: number;
  preserved_trade_count: number;
  message: string;
}

// --- Backtesting & Quant Analytics (`backtest.py`) ---

export interface BacktestRunRequest {
  run_name: string;
  strategy_id?: string | null;
  strategy_template: StrategyTemplate;
  symbols: string[];
  exchange?: Exchange;
  timeframe?: string;
  start_date: string;
  end_date: string;
  in_sample_ratio?: DecimalValue;
  initial_capital?: DecimalValue;
  position_size_pct?: DecimalValue;
  stop_loss_pct?: DecimalValue;
  target_pct?: DecimalValue;
  slippage_bps?: DecimalValue;
  charge_profile?: ChargeProfile;
  params?: Record<string, unknown>;
}

export interface BacktestTradeRecord {
  symbol: string;
  side: string;
  entry_ts: string;
  exit_ts: string;
  quantity: DecimalValue;
  entry_price: DecimalValue;
  exit_price: DecimalValue;
  gross_pnl: DecimalValue;
  total_costs: DecimalValue;
  net_pnl: DecimalValue;
  r_multiple: DecimalValue;
  sample_split: string;
  regime_label: string;
  exit_reason: string;
}

export interface EquityPoint {
  ts: string;
  equity: DecimalValue;
  drawdown_pct: DecimalValue;
}

export interface RegimeBreakdown {
  regime: string;
  trades: number;
  win_rate_pct: DecimalValue;
  net_pnl: DecimalValue;
}

export interface BacktestMetricsSummary {
  total_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate_pct: DecimalValue;
  avg_win: DecimalValue;
  avg_loss: DecimalValue;
  profit_factor?: DecimalValue | null;
  expectancy: DecimalValue;
  sharpe_ratio: DecimalValue;
  sortino_ratio: DecimalValue;
  max_drawdown_pct: DecimalValue;
  max_drawdown_inr: DecimalValue;
  net_return_pct: DecimalValue;
  final_equity: DecimalValue;
  total_costs: DecimalValue;
}

export interface BacktestRunResult {
  id: string;
  run_name: string;
  strategy_template: string;
  symbols: string[];
  timeframe: string;
  start_date: string;
  end_date: string;
  in_sample_cutoff?: string | null;
  initial_capital: DecimalValue;
  slippage_bps: DecimalValue;
  charge_profile: ChargeProfile;
  metrics: BacktestMetricsSummary;
  in_sample_metrics: BacktestMetricsSummary;
  out_of_sample_metrics: BacktestMetricsSummary;
  regime_breakdown: RegimeBreakdown[];
  equity_curve: EquityPoint[];
  trades: BacktestTradeRecord[];
  universe_caveat: string;
  data_source: string;
  created_at: string;
}

export interface StrategyAttributionRow {
  strategy_id?: string | null;
  strategy_name?: string;
  trades?: number;
  win_rate_pct?: DecimalValue;
  net_pnl?: DecimalValue;
  avg_r_multiple?: DecimalValue;
  [key: string]: unknown;
}

export interface MistakeCostRow {
  mistake_tag?: string;
  tag?: string;
  occurrences?: number;
  count?: number;
  total_net_pnl?: DecimalValue;
  net_pnl?: DecimalValue;
  [key: string]: unknown;
}

export interface StockAttributionRow {
  symbol: string;
  company_name: string;
  trades: number;
  wins: number;
  win_rate_pct: number;
  net_pnl: number;
}

export interface DayOfWeekAttributionRow {
  day: string;
  trades: number;
  wins: number;
  win_rate_pct: number;
  net_pnl: number;
}

export interface PortfolioAnalyticsResponse {
  portfolio_id: string;
  metrics: BacktestMetricsSummary;
  equity_curve: EquityPoint[];
  sector_exposure: Record<string, DecimalValue>;
  asset_allocation?: Record<string, DecimalValue>;
  consecutive_losses: number;
  max_consecutive_losses: number;
  strategy_attribution: StrategyAttributionRow[];
  stock_attribution?: StockAttributionRow[];
  day_of_week_attribution?: DayOfWeekAttributionRow[];
  mistake_cost_breakdown: MistakeCostRow[];
  ai_insights: string[];
}

// --- Journal, Playbook, Watchlists, Alerts & Grounded AI (`journal.py`) ---

export interface StrategyCreateRequest {
  name: string;
  category?: StrategyCategory;
  rules_markdown?: string;
  target_rr?: DecimalValue;
  default_timeframe?: string;
}

export interface StrategyRecord extends StrategyCreateRequest {
  id: string;
  updated_at: string;
}

export interface StrategyUpdateRequest {
  name?: string | null;
  category?: StrategyCategory | null;
  rules_markdown?: string | null;
  target_rr?: DecimalValue | null;
  default_timeframe?: string | null;
}

export interface JournalEntryCreateRequest {
  portfolio_id: string;
  order_id?: string | null;
  strategy_id?: string | null;
  symbol: string;
  side: OrderSide;
  entry_price?: DecimalValue | null;
  exit_price?: DecimalValue | null;
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
  realized_net_pnl?: DecimalValue | null;
  intended_holding_months?: number | null;
  conviction?: number;
  thesis?: string;
  entry_reason?: string;
  exit_reason?: string;
  risk_factors?: string;
  market_conditions?: string;
  exit_reflection?: string;
  emotional_state?: EmotionalState;
  mistake_tags?: string[];
  screenshot_paths?: string[];
}

export interface JournalEntryUpdateRequest {
  strategy_id?: string | null;
  thesis?: string | null;
  entry_reason?: string | null;
  exit_reason?: string | null;
  risk_factors?: string | null;
  market_conditions?: string | null;
  intended_holding_months?: number | null;
  planned_sl?: DecimalValue | null;
  planned_target?: DecimalValue | null;
  exit_reflection?: string | null;
  emotional_state?: EmotionalState | null;
  mistake_tags?: string[] | null;
  conviction?: number | null;
  screenshot_paths?: string[] | null;
}

export interface JournalEntryRecord extends JournalEntryCreateRequest {
  id: string;
  r_multiple?: DecimalValue | null;
  created_at: string;
  updated_at: string;
}

export interface WatchlistCreateRequest {
  name: string;
}

export interface WatchlistUpdateRequest {
  name: string;
}

export interface WatchlistReorderRequest {
  symbols: string[];
}

export interface WatchlistAddItemRequest {
  symbol: string;
  exchange?: Exchange;
  notes?: string;
}

export interface WatchlistItemRecord {
  id?: string;
  watchlist_id?: string;
  symbol: string;
  exchange: Exchange;
  notes?: string;
  sort_order?: number;
  company_name?: string;
  sector?: string;
  last_price?: DecimalValue | null;
  prev_close?: DecimalValue | null;
  change_pct?: DecimalValue | null;
  freshness_tier?: FreshnessTier | null;
  data_source?: string | null;
  added_at?: string;
}

export interface WatchlistRecord {
  id: string;
  name: string;
  items: WatchlistItemRecord[];
  created_at?: string;
}

export interface AlertCreateRequest {
  symbol: string;
  exchange?: Exchange;
  condition: AlertCondition;
  threshold: DecimalValue;
}

export interface AlertRecord {
  id: string;
  user_id?: string;
  symbol: string;
  exchange: Exchange;
  condition: AlertCondition;
  threshold: DecimalValue;
  is_active?: boolean;
  triggered_at?: string | null;
  triggered?: boolean;
  status?: string;
  current_value?: DecimalValue | null;
  message?: string;
  created_at?: string;
}

export interface AlertEvaluationResponse {
  evaluated_count: number;
  triggered_count: number;
  triggered_alerts: AlertRecord[];
}

export interface AIAssistantQueryRequest {
  portfolio_id: string;
  question: string;
}

export interface AIAssistantQueryResponse {
  answer_markdown: string;
  cited_order_ids: string[];
  cited_journal_ids: string[];
  grounded_mode: string;
}

// --- Multi-User Accounts & Per-User Workspace Preferences (`profile.py`) ---

export type NavLayout = "top_tabs" | "sidebar" | "both";
export type CompactDensity = "compact" | "comfortable";
export type PreferredMarket = "NSE" | "BSE" | "BOTH";
export type ChartTimeframe = "1m" | "5m" | "15m" | "30m" | "1h" | "1d" | "1wk" | "1mo";

export interface UserPreferences {
  theme: "dark" | "light";
  nav_layout: NavLayout;
  compact_density: CompactDensity;
  beginner_explain_mode: boolean;
  preferred_market: PreferredMarket;
  tab_order: string[];
  hidden_tabs: string[];
  pinned_symbol_tabs: string[];
  desk_panel_order: string[];
  overview_panel_order: string[];
  default_charge_profile: ChargeProfile;
  default_slippage_bps: DecimalValue;
  default_timeframe: ChartTimeframe;
  default_order_type?: OrderType;
  data_refresh_seconds?: number;
  notifications_enabled?: boolean;
  default_portfolio_id?: string | null;
}

export interface UserProfileSettingsResponse {
  user_id: string;
  username?: string | null;
  email?: string | null;
  display_name: string;
  auth_mode: string;
  preferences: UserPreferences;
  created_at?: string | null;
  updated_at: string;
}

export interface UserProfileSettingsUpdateRequest {
  display_name?: string | null;
  preferences?: UserPreferences | null;
}

export interface AccountRegisterRequest {
  username: string;
  display_name: string;
  email?: string | null;
  password: string;
  initial_capital?: DecimalValue;
  preferred_market?: PreferredMarket;
  charge_profile?: ChargeProfile;
}

export interface AccountLoginRequest {
  identifier: string;
  password: string;
}

export interface AccountAuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfileSettingsResponse;
}

export interface PublicAccountSummary {
  user_id: string;
  username: string;
  display_name: string;
  created_at: string;
}

export interface PasswordChangeRequest {
  current_password: string;
  new_password: string;
}

export interface ForgotPasswordRequest {
  identifier: string;
}

export interface ForgotPasswordResponse {
  message: string;
  reset_token?: string | null;
  expires_in_minutes: number;
  delivery_mode: string;
}

export interface ResetPasswordRequest {
  reset_token: string;
  new_password: string;
}

// --- Admin Telemetry ---

export interface SystemLeaderboardEntry {
  rank: number;
  trader_handle: string;
  portfolio_name: string;
  return_pct: DecimalValue;
  net_equity: DecimalValue;
  realized_pnl: DecimalValue;
  trades_count: number;
}

export interface SystemTelemetryResponse {
  status: string;
  db_mode: string;
  db_healthy: boolean;
  db_latency_ms?: number | null;
  auth_mode: string;
  active_quote_provider: string;
  environment: string;
  is_vercel: boolean;
  stats: Record<string, number>;
  recent_audit_events: Array<Record<string, string>>;
  leaderboard: SystemLeaderboardEntry[];
  timestamp: string;
  disclaimer: string;
}

// --- AI Stock Analyst (Swing + Positional) (`analysis.py`) ---

export type AnalysisVerdict = "FAVORABLE" | "WAIT" | "NOT_FAVORABLE";
export type AnalysisHorizon = "SWING" | "POSITIONAL";
export type AnalysisMode = "DETERMINISTIC" | "GEMINI_GROUNDED";

export interface StockAnalysisRequest {
  symbol: string;
  exchange?: Exchange;
  refresh?: boolean;
}

export interface FactorScore {
  key: string;
  label: string;
  score: DecimalValue | null;
  label_text: string;
  available: boolean;
  detail: string;
  metrics: string[];
}

export interface HorizonSuggestion {
  horizon: AnalysisHorizon;
  horizon_label: string;
  verdict: AnalysisVerdict;
  favorable_to_buy: boolean;
  score: DecimalValue;
  confidence: number;
  summary: string;
  entry_low: DecimalValue;
  entry_high: DecimalValue;
  stop_loss: DecimalValue;
  target_1: DecimalValue;
  target_2: DecimalValue;
  risk_reward: DecimalValue;
  risk_pct: DecimalValue;
  reward_pct: DecimalValue;
  reasons: string[];
  risks: string[];
  llm_summary?: string | null;
}

export interface StockNewsItem {
  title: string;
  publisher: string;
  url: string;
  published_at?: string | null;
  source: string;
  sentiment_label: string;
  sentiment_score: DecimalValue;
  high_severity_negative: boolean;
}

export interface FundamentalsSnapshot {
  available: boolean;
  source: string;
  as_of?: string | null;
  error: string;
  company_name: string;
  sector: string;
  industry: string;
  business_summary: string;
  market_cap?: DecimalValue | null;
  trailing_pe?: DecimalValue | null;
  forward_pe?: DecimalValue | null;
  price_to_book?: DecimalValue | null;
  roe_pct?: DecimalValue | null;
  debt_to_equity?: DecimalValue | null;
  revenue_growth_pct?: DecimalValue | null;
  earnings_growth_pct?: DecimalValue | null;
  profit_margin_pct?: DecimalValue | null;
  operating_margin_pct?: DecimalValue | null;
  dividend_yield_pct?: DecimalValue | null;
  beta?: DecimalValue | null;
  trailing_eps?: DecimalValue | null;
  book_value?: DecimalValue | null;
  target_mean_price?: DecimalValue | null;
  recommendation_key: string;
  analyst_count?: number | null;
}

export interface AnalysisSourceStatus {
  name: string;
  status: string;
  detail: string;
}

export interface StockAnalysisResponse {
  symbol: string;
  exchange: Exchange;
  company_name: string;
  sector: string;
  generated_at: string;
  last_price: DecimalValue;
  change_pct?: DecimalValue | null;
  price_source: string;
  price_freshness_tier?: FreshnessTier | null;
  analysis_mode: AnalysisMode;
  factors: FactorScore[];
  swing: HorizonSuggestion;
  positional: HorizonSuggestion;
  news: StockNewsItem[];
  news_summary: string;
  fundamentals: FundamentalsSnapshot;
  sources: AnalysisSourceStatus[];
  disclaimer: string;
}

// --- Deterministic Swing & Positional Signals (`app/schemas/signal.py`) ---

export type SignalStatus = "BUY" | "WAIT" | "AVOID";
export type SignalMode = "swing" | "positional";

export interface SignalChecklistItem {
  key: string;
  category: string;
  label: string;
  passed: boolean;
  detail: string;
  mandatory: boolean;
  weight: number;
}

export interface SignalRegime {
  as_of?: string | null;
  allow_new_buy: boolean;
  nifty_close?: number | null;
  nifty_sma?: number | null;
  nifty_ma_length: number;
  nifty_above_sma?: boolean | null;
  breadth_pct?: number | null;
  breadth_min_pct: number;
  breadth_available: boolean;
  breadth_coverage_pct?: number | null;
  breadth_ma_length: number;
  flags: string[];
  explanation: string;
}

export interface SignalTradePlan {
  mode: string;
  setup?: string | null;
  entry: DecimalValue;
  stop_loss: DecimalValue;
  target_1: DecimalValue;
  target_2: DecimalValue;
  quantity: number;
  risk_per_share: DecimalValue;
  risk_amount: DecimalValue;
  position_value: DecimalValue;
  reward_risk_t1: DecimalValue;
  reward_risk_t2: DecimalValue;
  capital: DecimalValue;
  tick_size: DecimalValue;
  resistance?: DecimalValue | null;
  atr: DecimalValue;
  binding_cap: string;
  entry_type: string;
}

export interface BacktestHeadline {
  sample_size: number;
  trade_count: number;
  win_rate_pct: number;
  avg_r: number;
  expectancy_r: number;
  profit_factor?: number | null;
  max_drawdown_r: number;
  total_r: number;
  total_net_pnl: number;
  avg_holding_days: number;
  top5_profit_share_pct?: number | null;
}

export interface BacktestPeriod {
  start: string;
  end: string;
  split_date: string;
  split_fraction: number;
}

export interface SignedBacktestStats {
  sample_size: number;
  period: BacktestPeriod;
  all: BacktestHeadline;
  in_sample: BacktestHeadline;
  out_of_sample: BacktestHeadline;
  caveats: string[];
  generated_at?: string | null;
  config_hash: string;
}

export interface ContextSourceStatus {
  name: string;
  status: "OK" | "NO_DATA" | "ERROR" | "DISABLED" | string;
  detail: string;
  as_of?: string | null;
  url?: string | null;
}

export interface ContextRule {
  rule_id: string;
  action: "WAIT" | "AVOID";
  reason: string;
  detail: string;
  source: string;
}

export interface ContextDecision {
  core_status: SignalStatus;
  final_status: SignalStatus;
  downgraded: boolean;
  downgrade_reason?: string | null;
  reasons: string[];
  rules: ContextRule[];
  flags: string[];
}

export interface ContextNewsItem {
  title: string;
  url: string;
  published_at?: string | null;
  source: string;
  publisher: string;
  raw_text: string;
  event_type: string;
  direction: string;
  severity: string;
  summary: string;
  classification: string;
  severe: boolean;
}

export interface ContextNewsSection {
  enabled: boolean;
  status: string;
  items: ContextNewsItem[];
  severe_count: number;
  sources: ContextSourceStatus[];
}

export interface ShareholdingRow {
  quarter_end: string;
  as_of?: string | null;
  fii_pct?: number | null;
  dii_pct?: number | null;
  mf_pct?: number | null;
  promoter_pct?: number | null;
  promoter_pledged_pct?: number | null;
  institutional_total_pct?: number | null;
  source: string;
}

export interface DealRow {
  date: string;
  deal_type: string;
  side: string;
  quantity?: number | null;
  price?: number | null;
  client: string;
}

export interface FnoRow {
  as_of: string;
  pcr?: number | null;
  oi_change_pct?: number | null;
  price_change_pct?: number | null;
  build_up: string;
}

export interface FlowRow {
  as_of: string;
  fii_net?: number | null;
  dii_net?: number | null;
}

export interface ContextInstitutionsSection {
  enabled: boolean;
  status: string;
  as_of?: string | null;
  shareholding_lag_days?: number | null;
  shareholding: ShareholdingRow[];
  delivery_latest_pct?: number | null;
  delivery_avg_pct?: number | null;
  deals: DealRow[];
  fno?: FnoRow | null;
  flows?: FlowRow | null;
  sources: ContextSourceStatus[];
}

export interface MentionMetricsSchema {
  source: string;
  as_of?: string | null;
  latest_date?: string | null;
  latest_value?: number | null;
  baseline_mean?: number | null;
  spike_ratio?: number | null;
  zscore?: number | null;
  spike: boolean;
  samples: number;
  negative_score?: number | null;
  negative_spike: boolean;
  cadence_limited: boolean;
}

export interface ContextSocialSection {
  enabled: boolean;
  status: string;
  spike: boolean;
  euphoria: boolean;
  euphoria_detail: string;
  trends?: MentionMetricsSchema | null;
  reddit?: MentionMetricsSchema | null;
  sources: ContextSourceStatus[];
}

export interface SignalContext {
  enabled: boolean;
  decision: ContextDecision;
  flags: string[];
  downgrade_reason?: string | null;
  rules: ContextRule[];
  sources: ContextSourceStatus[];
  news: ContextNewsSection;
  institutions: ContextInstitutionsSection;
  social: ContextSocialSection;
}

export interface SignalResponse {
  symbol: string;
  exchange: Exchange;
  company_name: string;
  mode: SignalMode;
  status: SignalStatus;
  confidence: number;
  confidence_note: string;
  summary: string;
  reasons_passed: SignalChecklistItem[];
  reasons_failed: SignalChecklistItem[];
  regime: SignalRegime;
  setup?: string | null;
  plan?: SignalTradePlan | null;
  backtest_stats?: SignedBacktestStats | null;
  reference_close?: number | null;
  price_basis: string;
  data_source: string;
  data_timestamp: string;
  weekly_completed_through?: string | null;
  flags: string[];
  context: SignalContext;
  disclaimer: string;
}

// --- S&P1 AI Stock Analyst Screener (`app/schemas/analysis.py`) ---

export type Sp1ScreenerMode = "both" | "swing" | "positional";
export type Sp1UniverseId =
  | "nifty500"
  | "total_market_750"
  | "smallcap_250"
  | "smallcap_500"
  | "microcap_250"
  | "all_nse_eq";

export interface Sp1ScreenerRequest {
  mode?: Sp1ScreenerMode;
  universe?: Sp1UniverseId;
  min_score?: number;
  limit?: number;
  min_turnover_cr?: number | null;
  min_price?: number | null;
  exclude_circuit_locked?: boolean;
  offset?: number;
  batch_size?: number | null;
}

export interface Sp1ScreenerHit {
  symbol: string;
  company_name: string;
  industry: string;
  cap_tier: string;
  exchange: Exchange;
  as_of_session: string;
  last_price: number;
  primary_horizon: "SWING" | "POSITIONAL" | "BOTH";
  best_score: number;
  swing_score: number;
  positional_score: number;
  tech_score: number;
  mood_score: number;
  swing_buy: boolean;
  positional_buy: boolean;
  entry_low: number;
  entry_high: number;
  stop_loss: number;
  target_1: number;
  target_2: number;
  risk_reward: number;
  risk_pct: number;
  reward_pct: number;
  rsi14?: number | null;
  return_20d_pct?: number | null;
  return_50d_pct?: number | null;
  rel_volume?: number | null;
  avg_turnover_20d_cr?: number | null;
  rs_vs_nifty_50d_pct?: number | null;
  drawdown_from_52w_high_pct?: number | null;
}

export interface Sp1ScreenerResponse {
  as_of_session?: string | null;
  mode: Sp1ScreenerMode;
  universe: Sp1UniverseId;
  universe_label: string;
  min_score: number;
  universe_size: number;
  scanned_count: number;
  offset: number;
  batch_scanned: number;
  total_symbols: number;
  has_more: boolean;
  prefilter_passed: number;
  filtered_out_price: number;
  filtered_out_turnover: number;
  filtered_out_circuit: number;
  buy_count: number;
  swing_buy_count: number;
  positional_buy_count: number;
  both_buy_count: number;
  data_source: string;
  cache_available: boolean;
  note: string;
  disclaimer: string;
  items: Sp1ScreenerHit[];
}

// --- Daily Swing & Positional Screens (`app/schemas/screens.py`) ---

export type ScreenId =
  | "stage2"
  | "swing_pullback"
  | "breakout_55d"
  | "vcp_base"
  | "high_52w"
  | "volume_shockers"
  | "rs_leaders"
  | "rsi_screen"
  | "supertrend"
  | "macd_cross"
  | "ma_cross"
  | "breakdown"
  | "convergence";

export interface ScreenStock {
  symbol: string;
  company_name: string;
  industry: string;
  cap_tier: string;
  exchange: Exchange;
  as_of_session?: string | null;
  last_price: number;
  day_change_pct?: number | null;
  stage?: number | null;
  stage_label: string;
  stage2: boolean;
  stage2_since?: string | null;
  rs_rating?: number | null;
  return_1m_pct?: number | null;
  return_3m_pct?: number | null;
  return_6m_pct?: number | null;
  return_9m_pct?: number | null;
  return_12m_pct?: number | null;
  rsi14?: number | null;
  rsi_state?: string | null;
  ema20?: number | null;
  ema50?: number | null;
  ema200?: number | null;
  dist_from_ema20_pct?: number | null;
  dist_from_ema50_pct?: number | null;
  atr_pct?: number | null;
  adr20_pct?: number | null;
  macd?: number | null;
  macd_hist?: number | null;
  macd_cross_recent: boolean;
  supertrend_dir?: number | null;
  supertrend_flip_recent: boolean;
  ma_cross_signal?: string | null;
  high52?: number | null;
  low52?: number | null;
  dist_from_52w_high_pct?: number | null;
  dist_from_52w_low_pct?: number | null;
  touched_52w_high: boolean;
  closed_above_old_high: boolean;
  near_52w_high: boolean;
  rel_volume_50d?: number | null;
  traded_value_cr?: number | null;
  avg_turnover_20d_cr?: number | null;
  vol_surge_2d: boolean;
  volume_dryup: boolean;
  breakout_55d: boolean;
  breakout_high?: number | null;
  breakout_above_pct?: number | null;
  breakout_strong_volume: boolean;
  swing_low_10d?: number | null;
  vcp_contractions: number;
  vcp_last_fall_pct?: number | null;
  vcp_pivot?: number | null;
  dist_from_pivot_pct?: number | null;
  base_quality_score?: number | null;
  failed_breakout: boolean;
  matched_screens: ScreenId[];
  screen_reason: string;
}

export interface ScreenMeta {
  id: string;
  title: string;
  tagline: string;
  description: string;
  rules: string[];
}

export interface ScreenSummary extends ScreenMeta {
  count: number;
  top_symbols: string[];
}

export interface ScreensOverviewResponse {
  as_of_session?: string | null;
  universe: Sp1UniverseId;
  universe_label: string;
  universe_size: number;
  scanned_count: number;
  data_source: string;
  cache_available: boolean;
  note: string;
  screens: ScreenSummary[];
  disclaimer: string;
}

export interface ScreenResultResponse {
  screen: ScreenMeta;
  as_of_session?: string | null;
  universe: Sp1UniverseId;
  universe_label: string;
  universe_size: number;
  scanned_count: number;
  match_count: number;
  data_source: string;
  cache_available: boolean;
  note: string;
  items: ScreenStock[];
}

export interface NiftyWeekPoint {
  week_start: string;
  open: number;
  close: number;
  change_pct: number;
  up: boolean;
}

export interface SectorLeader {
  industry: string;
  count: number;
  avg_change_1m_pct?: number | null;
  stage2_count: number;
  stage2_share_pct: number;
}

export interface MorningBriefResponse {
  as_of_session?: string | null;
  universe: Sp1UniverseId;
  universe_label: string;
  universe_size: number;
  scanned_count: number;
  cache_available: boolean;
  data_source: string;
  note: string;
  nifty_close?: number | null;
  nifty_change_pct?: number | null;
  nifty_sma50?: number | null;
  nifty_sma200?: number | null;
  nifty_above_sma50?: boolean | null;
  nifty_above_sma200?: boolean | null;
  nifty_dist_from_52w_high_pct?: number | null;
  regime_label: string;
  regime_note: string;
  pct_above_sma200: number;
  pct_above_sma50: number;
  stage2_count: number;
  new_stage2_count: number;
  breakouts_55d_count: number;
  high_52w_count: number;
  volume_shockers_count: number;
  vcp_count: number;
  swing_pullback_count: number;
  rs_leaders_count: number;
  new_stage2: ScreenStock[];
  breakouts: ScreenStock[];
  leading_sectors: SectorLeader[];
  weekly_timeline: NiftyWeekPoint[];
}

export interface CompareStock {
  symbol: string;
  company_name: string;
  industry: string;
  cap_tier: string;
  as_of_session?: string | null;
  last_price?: number | null;
  day_change_pct?: number | null;
  return_1m_pct?: number | null;
  return_3m_pct?: number | null;
  return_6m_pct?: number | null;
  return_12m_pct?: number | null;
  rsi14?: number | null;
  rs_rating?: number | null;
  stage?: number | null;
  stage_label: string;
  dist_from_52w_high_pct?: number | null;
  rel_volume_50d?: number | null;
  atr_pct?: number | null;
  matched_screens: ScreenId[];
  sparkline: number[];
}

export interface CompareResponse {
  as_of_session?: string | null;
  scanned_count: number;
  cache_available: boolean;
  note: string;
  benchmark_symbol: string;
  benchmark_sparkline: number[];
  benchmark_return_1y_pct?: number | null;
  stocks: CompareStock[];
}

export interface StockMetricsResponse {
  found: boolean;
  symbol: string;
  company_name: string;
  industry: string;
  cap_tier: string;
  as_of_session?: string | null;
  last_price?: number | null;
  day_change_pct?: number | null;
  rs_rating?: number | null;
  stage?: number | null;
  stage_label: string;
  stage2_since?: string | null;
  rsi14?: number | null;
  vcp_contractions: number;
  base_quality_score?: number | null;
  dist_from_52w_high_pct?: number | null;
  dist_from_pivot_pct?: number | null;
  volume_dryup: boolean;
  rel_volume_50d?: number | null;
  matched_screens: ScreenId[];
}

// --- Free-Tier Market Intelligence (Global/Macro, FII/DII, News) ---

export interface GlobalMacroQuote {
  group: "Americas" | "Europe" | "Asia" | "Macro" | string;
  symbol: string;
  name: string;
  price: number | null;
  prev_close: number | null;
  change: number | null;
  change_pct: number | null;
  freshness: "DELAYED" | "UNAVAILABLE" | string;
  source: string;
  updated_at: string;
}

export interface GlobalMacroResponse {
  generated_at: string;
  freshness: string;
  disclaimer: string;
  groups: Record<string, GlobalMacroQuote[]>;
  items: GlobalMacroQuote[];
}

export interface FiiDiiRow {
  category: string;
  date: string | null;
  buy_value: number | null;
  sell_value: number | null;
  net_value: number | null;
}

export interface FiiDiiResponse {
  status: "OK" | "UNAVAILABLE" | string;
  freshness: "PROVISIONAL_EOD" | "UNAVAILABLE" | string;
  source: string;
  reporting_date: string | null;
  fii: FiiDiiRow | null;
  dii: FiiDiiRow | null;
  raw: FiiDiiRow[];
  note: string;
  fetched_at: string;
}

export interface MarketNewsItem {
  title: string;
  publisher: string;
  url: string;
  published_at: string | null;
  source: string;
}

export interface MarketNewsResponse {
  status: "OK" | "EMPTY" | "UNAVAILABLE" | string;
  query: string;
  source: string;
  fetched_at: string;
  items: MarketNewsItem[];
  note?: string;
}

export type FlowTimeframe = "daily" | "weekly" | "monthly";

export interface FlowSectorItem {
  sector: string;
  avg_pct: number;
  inflow_cr: number;
  outflow_cr: number;
  net_flow_cr: number;
  total_cr: number;
  rel_volume: number;
  surge: boolean;
  line_density: number;
  stock_count: number;
  up_count: number;
  down_count: number;
  leader_symbol: string;
  leader_name: string;
  leader_pct: number;
  leader_turnover_cr: number;
}

export interface FlowStockItem {
  symbol: string;
  name: string;
  sector: string;
  exchange: Exchange;
  price: number;
  pct_change: number;
  inflow_cr: number;
  outflow_cr: number;
  net_flow_cr: number;
  turnover_cr: number;
  rel_volume: number;
  surge: boolean;
  line_density: number;
  bubble_size: number;
}

export interface MarketFlowResponse {
  timeframe: FlowTimeframe;
  status: "OK" | "INSUFFICIENT_HISTORY" | "UNAVAILABLE" | string;
  period_label: string;
  footer_period_phrase: string;
  as_of_date?: string | null;
  window_start?: string | null;
  window_end?: string | null;
  sessions_available: number;
  sessions_required: number;
  total_stocks: number;
  up_count: number;
  down_count: number;
  inflow_total_cr: number;
  outflow_total_cr: number;
  sectors: FlowSectorItem[];
  inflows: FlowStockItem[];
  outflows: FlowStockItem[];
  source: string;
  generated_at: string;
  note?: string | null;
}
