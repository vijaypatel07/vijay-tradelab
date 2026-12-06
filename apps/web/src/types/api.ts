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
export type OrderType = "MARKET" | "LIMIT" | "STOP";
export type OrderStatus = "OPEN" | "PARTIAL" | "FILLED" | "CANCELLED" | "REJECTED";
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
  | "RSI_MEAN_REVERSION"
  | "MACD_TREND"
  | "BREAKOUT_20D";

export type AlertCondition = "ABOVE" | "BELOW" | "RSI_BELOW" | "RSI_ABOVE";

export interface HealthStatus {
  status: string;
  db_mode: string;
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
  source: string;
  freshness_tier: FreshnessTier;
  quote_ts: string;
  cached: boolean;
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
  bars: CandleBar[];
  indicators: IndicatorPoint[];
}

export interface SymbolSearchItem {
  symbol: string;
  exchange: Exchange;
  company_name: string;
  sector: string;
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
  timeframe?: string;
  rsi_below?: DecimalValue | null;
  rsi_above?: DecimalValue | null;
  above_ema20?: boolean | null;
  min_rel_volume?: DecimalValue | null;
  macd_bullish_only?: boolean;
}

export interface ScannerHit {
  symbol: string;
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
  status: OrderStatus;
  rejection_reason: string;
  data_source: string;
  data_freshness: FreshnessTier;
  created_at: string;
  executions: ExecutionRecord[];
}

export interface PositionView {
  id: string;
  portfolio_id: string;
  symbol: string;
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

export interface PortfolioAnalyticsResponse {
  portfolio_id: string;
  metrics: BacktestMetricsSummary;
  equity_curve: EquityPoint[];
  sector_exposure: Record<string, DecimalValue>;
  consecutive_losses: number;
  max_consecutive_losses: number;
  strategy_attribution: StrategyAttributionRow[];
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
  conviction?: number;
  thesis?: string;
  exit_reflection?: string;
  emotional_state?: EmotionalState;
  mistake_tags?: string[];
  screenshot_paths?: string[];
}

export interface JournalEntryUpdateRequest {
  strategy_id?: string | null;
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

export interface WatchlistAddItemRequest {
  symbol: string;
  exchange?: Exchange;
  notes?: string;
}

export interface WatchlistItemRecord {
  id?: string;
  symbol: string;
  exchange: Exchange;
  notes?: string;
  last_price?: DecimalValue | null;
  change_pct?: DecimalValue | null;
  freshness_tier?: FreshnessTier | null;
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
export type ChartTimeframe = "5m" | "15m" | "1h" | "1d";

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
  default_portfolio_id?: string | null;
}

export interface UserProfileSettingsResponse {
  user_id: string;
  username?: string | null;
  email?: string | null;
  display_name: string;
  auth_mode: string;
  preferences: UserPreferences;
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
