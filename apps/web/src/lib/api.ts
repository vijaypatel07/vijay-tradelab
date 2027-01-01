import {
  getLocalAccountToken,
  getLocalDevUserId,
  getSupabaseAccessToken,
  isSupabaseConfigured,
} from "@/lib/supabase";
import type {
  AIAssistantQueryRequest,
  AIAssistantQueryResponse,
  AccountAuthResponse,
  AccountLoginRequest,
  AccountRegisterRequest,
  AlertCreateRequest,
  AlertEvaluationResponse,
  AlertRecord,
  BacktestRunRequest,
  BacktestRunResult,
  CandleSeriesResponse,
  CompareResponse,
  Exchange,
  FlowTimeframe,
  FiiDiiResponse,
  ForgotPasswordRequest,
  ForgotPasswordResponse,
  GlobalMacroResponse,
  MarketNewsResponse,
  FundsAdjustmentRequest,
  FundsLedgerItem,
  HealthStatus,
  JournalEntryCreateRequest,
  JournalEntryRecord,
  JournalEntryUpdateRequest,
  MarketDepthResponse,
  MarketFlowResponse,
  MarketOverviewResponse,
  MarketStatusInfo,
  MorningBriefResponse,
  OrderModifyRequest,
  OrderPlaceRequest,
  OrderPreviewRequest,
  OrderPreviewResponse,
  OrderRecord,
  PasswordChangeRequest,
  PortfolioAnalyticsResponse,
  PortfolioCreateRequest,
  PortfolioResetRequest,
  PortfolioResetResponse,
  PortfolioSummary,
  PortfolioWorkspaceResponse,
  PositionUpdateRequest,
  PositionView,
  ProviderHealthItem,
  PublicAccountSummary,
  QuoteSnapshot,
  ResetPasswordRequest,
  ScannerHit,
  ScannerRequest,
  ScreenResultResponse,
  ScreensOverviewResponse,
  SignalMode,
  SignalResponse,
  Sp1ScreenerRequest,
  Sp1ScreenerResponse,
  Sp1UniverseId,
  StockAnalysisRequest,
  StockAnalysisResponse,
  StockMetricsResponse,
  StrategyCreateRequest,
  StrategyRecord,
  StrategyUpdateRequest,
  SymbolSearchItem,
  SystemTelemetryResponse,
  TradeHistoryResponse,
  UserProfileSettingsResponse,
  UserProfileSettingsUpdateRequest,
  WatchlistAddItemRequest,
  WatchlistCreateRequest,
  WatchlistItemRecord,
  WatchlistRecord,
  WatchlistReorderRequest,
  WatchlistUpdateRequest,
} from "@/types/api";

export function getApiBaseUrl(): string {
  const configured = (process.env.NEXT_PUBLIC_QUANT_API_URL || "")
    .trim()
    .replace(/\/+$/, "");
  if (configured) {
    const configuredLocalhost =
      /^https?:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?(?:\/|$)/i.test(configured);
    if (
      configuredLocalhost &&
      typeof window !== "undefined" &&
      !["127.0.0.1", "localhost"].includes(window.location.hostname)
    ) {
      return "";
    }
    return configured;
  }
  if (typeof window !== "undefined") {
    const host = window.location.hostname;
    if (host && host !== "127.0.0.1" && host !== "localhost") {
      return "";
    }
  }
  return "http://127.0.0.1:8000";
}

export type ApiErrorCode =
  | "MARKET_DATA_UNAVAILABLE"
  | "QUANT_ENGINE_COLD_START"
  | "INDEX_NOT_SUPPORTED"
  | "SYMBOL_NOT_FOUND"
  | "UNAUTHORIZED"
  | "VALIDATION_ERROR"
  | "NETWORK_ERROR"
  | "HTTP_ERROR";

export class ApiError extends Error {
  status: number;
  code: ApiErrorCode;
  detail: string;
  retryable: boolean;

  constructor(
    message: string,
    options: {
      status?: number;
      code?: ApiErrorCode;
      detail?: string;
      retryable?: boolean;
    } = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status ?? 0;
    this.code = options.code ?? "HTTP_ERROR";
    this.detail = options.detail ?? message;
    this.retryable = options.retryable ?? false;
  }
}

type ColdStartListener = (waking: boolean) => void;
const coldStartListeners = new Set<ColdStartListener>();
let activeColdStartRequests = 0;
let backendConfirmedWarm = false;

export function subscribeColdStart(listener: ColdStartListener): () => void {
  coldStartListeners.add(listener);
  return () => {
    coldStartListeners.delete(listener);
  };
}

function notifyColdStart(waking: boolean) {
  if (waking) {
    activeColdStartRequests += 1;
    if (activeColdStartRequests === 1) {
      coldStartListeners.forEach((fn) => fn(true));
    }
  } else {
    activeColdStartRequests = Math.max(0, activeColdStartRequests - 1);
    if (activeColdStartRequests === 0) {
      coldStartListeners.forEach((fn) => fn(false));
    }
  }
}

function parseFastApiErrorDetail(payload: unknown, fallbackStatusText: string): {
  code?: string;
  detail: string;
} {
  if (!payload || typeof payload !== "object") {
    return { detail: fallbackStatusText || "Unexpected server response." };
  }
  const obj = payload as Record<string, unknown>;
  if (typeof obj.detail === "string") {
    return {
      code: typeof obj.code === "string" ? obj.code : undefined,
      detail: obj.detail,
    };
  }
  if (obj.detail && typeof obj.detail === "object" && !Array.isArray(obj.detail)) {
    const inner = obj.detail as Record<string, unknown>;
    return {
      code: typeof inner.code === "string" ? inner.code : undefined,
      detail:
        typeof inner.message === "string"
          ? inner.message
          : typeof inner.detail === "string"
            ? inner.detail
            : JSON.stringify(inner),
    };
  }
  if (Array.isArray(obj.detail)) {
    const msgs = obj.detail
      .map((item) => {
        if (item && typeof item === "object") {
          const entry = item as Record<string, unknown>;
          const loc = Array.isArray(entry.loc) ? entry.loc.slice(1).join(".") : "";
          const msg = typeof entry.msg === "string" ? entry.msg : JSON.stringify(entry);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return String(item);
      })
      .join(" | ");
    return { detail: msgs || fallbackStatusText };
  }
  if (typeof obj.message === "string") {
    return { detail: obj.message };
  }
  return { detail: fallbackStatusText || "Request failed." };
}

interface RequestOptions extends Omit<RequestInit, "body"> {
  body?: unknown;
  timeoutMs?: number;
  /** Skip client-side GET cache & force a fresh network call. */
  bypassCache?: boolean;
}

const SESSION_CACHE_PREFIX = "vtl_http_cache_v1:";
const memoryCache = new Map<string, { expiresAt: number; data: unknown }>();
const inFlightGets = new Map<string, Promise<unknown>>();

function getPublicCacheTtlMs(path: string, method: string): number {
  if (method !== "GET") return 0;
  if (path.includes("refresh=true")) return 0;
  if (path.startsWith("/api/v1/market/fii-dii")) return 15 * 60_000;
  if (path.startsWith("/api/v1/market/global-macro")) return 5 * 60_000;
  if (path.startsWith("/api/v1/market/news")) return 5 * 60_000;
  if (path.startsWith("/api/v1/market/candles/")) return 5 * 60_000;
  if (path.startsWith("/api/v1/market/search")) return 2 * 60_000;
  if (path.startsWith("/api/v1/market/overview")) return 60_000;
  if (path.startsWith("/api/v1/market/flow")) return 60_000;
  if (path.startsWith("/api/v1/market/status")) return 60_000;
  if (path.startsWith("/api/v1/market/quote/")) return 30_000;
  return 0;
}

function readCachedGet<T>(key: string): T | null {
  const now = Date.now();
  const mem = memoryCache.get(key);
  if (mem) {
    if (mem.expiresAt > now) return mem.data as T;
    memoryCache.delete(key);
  }
  if (typeof window !== "undefined") {
    try {
      const raw = window.sessionStorage.getItem(`${SESSION_CACHE_PREFIX}${key}`);
      if (raw) {
        const parsed = JSON.parse(raw) as { expiresAt: number; data: T };
        if (parsed && parsed.expiresAt > now) {
          memoryCache.set(key, parsed);
          return parsed.data;
        }
        window.sessionStorage.removeItem(`${SESSION_CACHE_PREFIX}${key}`);
      }
    } catch {
      /* ignore quota / privacy mode errors */
    }
  }
  return null;
}

function writeCachedGet(key: string, data: unknown, ttlMs: number): void {
  const entry = { expiresAt: Date.now() + ttlMs, data };
  memoryCache.set(key, entry);
  if (memoryCache.size > 150) {
    const oldestKey = memoryCache.keys().next().value;
    if (oldestKey) memoryCache.delete(oldestKey);
  }
  if (typeof window !== "undefined") {
    try {
      const serialized = JSON.stringify(entry);
      if (serialized.length < 400_000) {
        window.sessionStorage.setItem(`${SESSION_CACHE_PREFIX}${key}`, serialized);
      }
    } catch {
      /* ignore sessionStorage quota errors */
    }
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const {
    body,
    timeoutMs = 45000,
    headers: customHeaders,
    signal: externalSignal,
    bypassCache = false,
    ...rest
  } = options;

  const method = (rest.method ?? "GET").toUpperCase();
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const cacheTtlMs = bypassCache ? 0 : getPublicCacheTtlMs(normalizedPath, method);

  // Return fast cached value for public read-only market endpoints
  if (cacheTtlMs > 0) {
    const cached = readCachedGet<T>(normalizedPath);
    if (cached !== null) {
      return cached;
    }
    // Deduplicate concurrent identical GET requests (shared across widgets)
    if (!externalSignal) {
      const pending = inFlightGets.get(normalizedPath);
      if (pending) {
        return pending as Promise<T>;
      }
    }
  }

  const runRequest = async (): Promise<T> => {
    const headers = new Headers(customHeaders);
    if (body !== undefined && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }

    // Only attach Authorization on private/non-cached routes so CDN public cache hits cleanly
    if (cacheTtlMs === 0) {
      const supabaseToken = isSupabaseConfigured()
        ? await getSupabaseAccessToken()
        : null;
      if (supabaseToken) {
        headers.set("Authorization", `Bearer ${supabaseToken}`);
      } else {
        const localToken = getLocalAccountToken();
        if (localToken) {
          headers.set("Authorization", `Bearer ${localToken}`);
        } else if (!isSupabaseConfigured()) {
          headers.set("X-Dev-User-Id", getLocalDevUserId());
        }
      }
    }

    const controller = new AbortController();
    let abortedByTimeout = false;
    let abortedByCaller = false;

    if (externalSignal) {
      if (externalSignal.aborted) {
        abortedByCaller = true;
        controller.abort();
      } else {
        externalSignal.addEventListener(
          "abort",
          () => {
            abortedByCaller = true;
            controller.abort();
          },
          { once: true }
        );
      }
    }

    const timeoutTimer = setTimeout(() => {
      abortedByTimeout = true;
      controller.abort();
    }, timeoutMs);
    const coldStartDelayMs = backendConfirmedWarm ? 12000 : 4500;
    let coldStartMarked = false;
    const coldStartTimer = setTimeout(() => {
      coldStartMarked = true;
      notifyColdStart(true);
    }, coldStartDelayMs);

    const baseUrl = getApiBaseUrl();
    const url = `${baseUrl}${normalizedPath}`;

    try {
      const response = await fetch(url, {
        ...rest,
        headers,
        body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: controller.signal,
        cache: cacheTtlMs > 0 ? "default" : "no-store",
      });

    if (response.status < 502) {
      backendConfirmedWarm = true;
    }

    if (coldStartMarked) {
      coldStartMarked = false;
      notifyColdStart(false);
    }

    const text = await response.text();
    let parsed: unknown = null;
    if (text) {
      try {
        parsed = JSON.parse(text);
      } catch {
        const trimmed = text.trim();
        const looksHtml =
          trimmed.startsWith("<!DOCTYPE") ||
          trimmed.startsWith("<html") ||
          trimmed.includes("<body");
        parsed = {
          detail: looksHtml
            ? `API returned HTTP ${response.status} (${response.statusText || "HTML"}) instead of JSON. Ensure the FastAPI backend is deployed on /api/v1.`
            : trimmed.slice(0, 300),
        };
      }
    }

    if (!response.ok) {
      const { code, detail } = parseFastApiErrorDetail(parsed, response.statusText);
      const isMarketUnavailable =
        response.status === 503 &&
        (code === "MARKET_DATA_UNAVAILABLE" ||
          detail.toUpperCase().includes("MARKET_DATA_UNAVAILABLE"));

      if (isMarketUnavailable) {
        throw new ApiError(detail, {
          status: 503,
          code: "MARKET_DATA_UNAVAILABLE",
          detail,
          retryable: true,
        });
      }
      if (response.status === 401 || response.status === 403) {
        throw new ApiError(detail || "Authentication required.", {
          status: response.status,
          code: "UNAUTHORIZED",
          detail,
          retryable: false,
        });
      }
      if (response.status === 422 || response.status === 400) {
        const typedCode: ApiErrorCode =
          code === "INDEX_NOT_SUPPORTED" || code === "SYMBOL_NOT_FOUND"
            ? code
            : "VALIDATION_ERROR";
        throw new ApiError(detail, {
          status: response.status,
          code: typedCode,
          detail,
          retryable: false,
        });
      }
      throw new ApiError(detail, {
        status: response.status,
        code: "HTTP_ERROR",
        detail,
        retryable: response.status >= 500,
      });
    }

      if (cacheTtlMs > 0) {
        writeCachedGet(normalizedPath, parsed, cacheTtlMs);
      }
      return parsed as T;
    } catch (err) {
      if (coldStartMarked) {
        coldStartMarked = false;
        notifyColdStart(false);
      }
      if (err instanceof ApiError) {
        throw err;
      }
      if (abortedByCaller) {
        throw err instanceof Error ? err : new DOMException("Aborted", "AbortError");
      }
      if (
        abortedByTimeout ||
        (err instanceof DOMException && err.name === "AbortError")
      ) {
        throw new ApiError(
          "Quant Engine took too long to respond (possible cloud cold start). Please retry.",
          {
            status: 504,
            code: "QUANT_ENGINE_COLD_START",
            detail: "Request timed out while waking the FastAPI Quant Engine.",
            retryable: true,
          }
        );
      }
      const originLabel =
        baseUrl ||
        (typeof window !== "undefined" ? `${window.location.origin}/api/v1` : "/api/v1");
      const rawMsg = err instanceof Error ? err.message : "";
      const isGenericFetch =
        !rawMsg ||
        rawMsg === "Failed to fetch" ||
        rawMsg === "Load failed" ||
        rawMsg.startsWith("NetworkError");
      const msg = isGenericFetch
        ? baseUrl
          ? `Cannot connect to Quant Engine at ${baseUrl}. Ensure FastAPI is running or check NEXT_PUBLIC_QUANT_API_URL.`
          : `Cannot reach Vijay TradeLab API (${originLabel}). Ensure the FastAPI backend service and PostgreSQL database are deployed.`
        : rawMsg;
      throw new ApiError(msg, {
        status: 0,
        code: "NETWORK_ERROR",
        detail: `${msg} (Target: ${originLabel})`,
        retryable: true,
      });
    } finally {
      clearTimeout(timeoutTimer);
      clearTimeout(coldStartTimer);
    }
  };

  if (cacheTtlMs > 0 && !externalSignal) {
    const promise = runRequest().finally(() => {
      inFlightGets.delete(normalizedPath);
    });
    inFlightGets.set(normalizedPath, promise);
    return promise;
  }

  return runRequest();
}

export const quantApi = {
  health(): Promise<HealthStatus> {
    return apiFetch<HealthStatus>("/api/v1/health", { timeoutMs: 45000 });
  },

  getSystemTelemetry(): Promise<SystemTelemetryResponse> {
    return apiFetch<SystemTelemetryResponse>("/api/v1/system/telemetry", {
      timeoutMs: 15000,
    });
  },

  // --- Market Data ---
  getQuote(
    symbol: string,
    exchange: Exchange = "NSE",
    signal?: AbortSignal
  ): Promise<QuoteSnapshot> {
    const params = new URLSearchParams({ exchange });
    return apiFetch<QuoteSnapshot>(
      `/api/v1/market/quote/${encodeURIComponent(symbol.trim().toUpperCase())}?${params.toString()}`,
      { signal }
    );
  },

  getMarketDepth(
    symbol: string,
    exchange: Exchange = "NSE",
    signal?: AbortSignal
  ): Promise<MarketDepthResponse> {
    const params = new URLSearchParams({ exchange });
    return apiFetch<MarketDepthResponse>(
      `/api/v1/market/depth/${encodeURIComponent(symbol.trim().toUpperCase())}?${params.toString()}`,
      { signal }
    );
  },

  getCandles(
    symbol: string,
    timeframe = "1d",
    bars = 240,
    exchange: Exchange = "NSE",
    options?: { start_date?: string; end_date?: string; signal?: AbortSignal }
  ): Promise<CandleSeriesResponse> {
    const params = new URLSearchParams({
      timeframe,
      bars: String(bars),
      exchange,
    });
    if (options?.start_date) params.set("start_date", options.start_date);
    if (options?.end_date) params.set("end_date", options.end_date);
    return apiFetch<CandleSeriesResponse>(
      `/api/v1/market/candles/${encodeURIComponent(symbol.trim().toUpperCase())}?${params.toString()}`,
      { signal: options?.signal }
    );
  },

  searchSymbols(
    query: string,
    exchange: Exchange = "NSE",
    limit = 25,
    includeQuotes = false,
    options?: { sector?: string; signal?: AbortSignal }
  ): Promise<SymbolSearchItem[]> {
    const params = new URLSearchParams({
      q: query,
      exchange,
      limit: String(limit),
      include_quotes: includeQuotes ? "true" : "false",
    });
    if (options?.sector) params.set("sector", options.sector);
    return apiFetch<SymbolSearchItem[]>(`/api/v1/market/search?${params.toString()}`, {
      signal: options?.signal,
    });
  },

  getMarketStatus(exchange: Exchange = "NSE"): Promise<MarketStatusInfo> {
    return apiFetch<MarketStatusInfo>(
      `/api/v1/market/status?${new URLSearchParams({ exchange }).toString()}`
    );
  },

  getMarketOverview(): Promise<MarketOverviewResponse> {
    return apiFetch<MarketOverviewResponse>("/api/v1/market/overview", {
      timeoutMs: 25000,
    });
  },

  getMarketFlow(
    timeframe: FlowTimeframe = "daily",
    options?: { signal?: AbortSignal; bypassCache?: boolean }
  ): Promise<MarketFlowResponse> {
    return apiFetch<MarketFlowResponse>(
      `/api/v1/market/flow?timeframe=${encodeURIComponent(timeframe)}`,
      {
        timeoutMs: 25000,
        signal: options?.signal,
        bypassCache: options?.bypassCache,
      }
    );
  },

  getDeliveryScanner(
    timeframe: FlowTimeframe = "daily",
    options?: { signal?: AbortSignal; limit?: number }
  ): Promise<{
    status: "OK" | "UNAVAILABLE";
    timeframe: FlowTimeframe;
    as_of_date: string | null;
    sessions_available: number;
    source: string;
    rows: Array<{
      symbol: string;
      companyName: string;
      sector: string;
      price: number;
      pricePct: number;
      totalVolume: number;
      deliveryVolume: number;
      intradayVolume: number;
      deliveryValueCr: number;
      deliveryPctDaily: number;
      deliveryPctWeekly: number;
      deliveryPctMonthly: number;
      deliverySurgeX: number;
      streakDays: number;
      signal: "ACCUMULATION" | "DISTRIBUTION" | "WEAK_MOVE";
    }>;
    note?: string;
  }> {
    const limit = options?.limit ?? 120;
    return apiFetch(
      `/api/v1/market/delivery?timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`,
      {
        timeoutMs: 35000,
        signal: options?.signal,
      }
    );
  },

  runFunnerScan(payload: {
    mode: "strict" | "weighted";
    universe?: string;
    filters: Record<string, Record<string, string[]>>;
    up_to_stage?: number;
    max_results?: number;
  }): Promise<{
    status: "OK" | "GATE_BLOCKED";
    mode: "strict" | "weighted";
    universe?: string;
    up_to_stage?: number;
    max_results?: number;
    total_before_cap?: number;
    as_of_date: string;
    stage1_status: {
      regime: string;
      vix_zone: string;
      breadth: string;
      action: string;
      nifty_ret_20d_pct: number;
    };
    funnel_counts: {
      universe: number;
      stage1: number;
      stage2: number;
      stage3: number;
      stage4: number;
      stage5: number;
    };
    eliminations: Array<{
      stage: string;
      filter: string;
      removed: number;
      reason?: string;
    }>;
    sectors: Array<{
      sector: string;
      rotation_score: number;
      quadrant: string;
      rs_vs_nifty: string;
      stock_count: number;
    }>;
    candidates: Array<{
      symbol: string;
      company_name: string;
      sector: string;
      price: number;
      ret_20d_pct: number;
      ema_alignment: string;
      price_vs_ema: string;
      ema_slope: string;
      adx: number;
      rsi: number;
      rs_vs_nifty: string;
      dist_52w_pct: number;
      rvol: number;
      vol_trend: string;
      turnover_cr: number;
      vol_dry_up: string;
      delivery_trend: string;
      score: number;
      flags: string[];
    }>;
  }> {
    return apiFetch("/api/v1/funner-scan/run", {
      method: "POST",
      body: payload,
      timeoutMs: 60000,
    });
  },

  getQuotesBatch(
    symbols: string[],
    exchange: Exchange = "NSE"
  ): Promise<QuoteSnapshot[]> {
    if (!symbols.length) return Promise.resolve([]);
    const params = new URLSearchParams({
      symbols: symbols.join(","),
      exchange,
    });
    return apiFetch<QuoteSnapshot[]>(`/api/v1/market/quotes?${params.toString()}`, {
      timeoutMs: 20000,
    });
  },

  getProviderStatus(): Promise<ProviderHealthItem[]> {
    return apiFetch<ProviderHealthItem[]>("/api/v1/market/provider-status");
  },

  // --- Portfolios & Funds ---
  listPortfolios(): Promise<PortfolioSummary[]> {
    return apiFetch<PortfolioSummary[]>("/api/v1/portfolios");
  },

  createPortfolio(payload: PortfolioCreateRequest): Promise<PortfolioSummary> {
    return apiFetch<PortfolioSummary>("/api/v1/portfolios", {
      method: "POST",
      body: payload,
    });
  },

  getPortfolioSummary(portfolioId: string): Promise<PortfolioWorkspaceResponse> {
    return apiFetch<PortfolioWorkspaceResponse>(
      `/api/v1/portfolios/${encodeURIComponent(portfolioId)}/summary`
    );
  },

  getFundsLedger(portfolioId: string): Promise<FundsLedgerItem[]> {
    return apiFetch<FundsLedgerItem[]>(
      `/api/v1/portfolios/${encodeURIComponent(portfolioId)}/funds`
    );
  },

  adjustFunds(
    portfolioId: string,
    payload: FundsAdjustmentRequest
  ): Promise<FundsLedgerItem> {
    return apiFetch<FundsLedgerItem>(
      `/api/v1/portfolios/${encodeURIComponent(portfolioId)}/funds`,
      {
        method: "POST",
        body: payload,
      }
    );
  },

  resetPortfolio(
    portfolioId: string,
    payload: PortfolioResetRequest
  ): Promise<PortfolioResetResponse> {
    return apiFetch<PortfolioResetResponse>(
      `/api/v1/portfolios/${encodeURIComponent(portfolioId)}/reset`,
      {
        method: "POST",
        body: payload,
      }
    );
  },

  // --- Permanent Multi-Year Trade History ---
  getTradeHistory(
    portfolioId: string,
    params?: {
      symbol?: string;
      side?: string;
      date_from?: string;
      date_to?: string;
      sort_by?:
        | "executed_at"
        | "realized_net_pnl"
        | "pnl_pct"
        | "holding_days"
        | "execution_price"
        | "quantity"
        | "symbol";
      sort_dir?: "asc" | "desc";
    }
  ): Promise<TradeHistoryResponse> {
    const sp = new URLSearchParams({ portfolio_id: portfolioId });
    if (params?.symbol) sp.set("symbol", params.symbol);
    if (params?.side) sp.set("side", params.side);
    if (params?.date_from) sp.set("date_from", params.date_from);
    if (params?.date_to) sp.set("date_to", params.date_to);
    if (params?.sort_by) sp.set("sort_by", params.sort_by);
    if (params?.sort_dir) sp.set("sort_dir", params.sort_dir);
    return apiFetch<TradeHistoryResponse>(`/api/v1/trades?${sp.toString()}`);
  },

  getSymbolTradeHistory(
    symbol: string,
    portfolioId: string
  ): Promise<TradeHistoryResponse> {
    const sp = new URLSearchParams({ portfolio_id: portfolioId });
    return apiFetch<TradeHistoryResponse>(
      `/api/v1/trades/symbol/${encodeURIComponent(symbol.trim().toUpperCase())}?${sp.toString()}`
    );
  },

  // --- Orders & Execution ---
  previewOrder(payload: OrderPreviewRequest): Promise<OrderPreviewResponse> {
    return apiFetch<OrderPreviewResponse>("/api/v1/orders/preview", {
      method: "POST",
      body: payload,
    });
  },

  placeOrder(payload: OrderPlaceRequest): Promise<OrderRecord> {
    return apiFetch<OrderRecord>("/api/v1/orders", {
      method: "POST",
      body: payload,
    });
  },

  listOrders(portfolioId?: string): Promise<OrderRecord[]> {
    const qs = portfolioId
      ? `?${new URLSearchParams({ portfolio_id: portfolioId }).toString()}`
      : "";
    return apiFetch<OrderRecord[]>(`/api/v1/orders${qs}`);
  },

  cancelOrder(orderId: string): Promise<OrderRecord> {
    return apiFetch<OrderRecord>(
      `/api/v1/orders/${encodeURIComponent(orderId)}/cancel`,
      { method: "POST" }
    );
  },

  modifyOrder(
    orderId: string,
    payload: OrderModifyRequest
  ): Promise<OrderRecord> {
    return apiFetch<OrderRecord>(
      `/api/v1/orders/${encodeURIComponent(orderId)}`,
      { method: "PATCH", body: payload }
    );
  },

  updatePositionMeta(
    portfolioId: string,
    positionId: string,
    payload: PositionUpdateRequest
  ): Promise<PositionView> {
    return apiFetch<PositionView>(
      `/api/v1/portfolios/${encodeURIComponent(portfolioId)}/positions/${encodeURIComponent(positionId)}`,
      { method: "PATCH", body: payload }
    );
  },

  processRestingOrders(
    portfolioId?: string
  ): Promise<OrderRecord[]> {
    const qs = portfolioId
      ? `?${new URLSearchParams({ portfolio_id: portfolioId }).toString()}`
      : "";
    return apiFetch<OrderRecord[]>(`/api/v1/orders/process-resting${qs}`, {
      method: "POST",
    });
  },

  // --- Strategies & Journal ---
  listStrategies(): Promise<StrategyRecord[]> {
    return apiFetch<StrategyRecord[]>("/api/v1/strategies");
  },

  createStrategy(payload: StrategyCreateRequest): Promise<StrategyRecord> {
    return apiFetch<StrategyRecord>("/api/v1/strategies", {
      method: "POST",
      body: payload,
    });
  },

  updateStrategy(
    strategyId: string,
    payload: StrategyUpdateRequest
  ): Promise<StrategyRecord> {
    return apiFetch<StrategyRecord>(
      `/api/v1/strategies/${encodeURIComponent(strategyId)}`,
      { method: "PATCH", body: payload }
    );
  },

  deleteStrategy(strategyId: string): Promise<void> {
    return apiFetch<void>(
      `/api/v1/strategies/${encodeURIComponent(strategyId)}`,
      { method: "DELETE" }
    );
  },

  listJournalEntries(params?: {
    portfolio_id?: string;
    symbol?: string;
  }): Promise<JournalEntryRecord[]> {
    const sp = new URLSearchParams();
    if (params?.portfolio_id) sp.set("portfolio_id", params.portfolio_id);
    if (params?.symbol) sp.set("symbol", params.symbol);
    const qs = sp.toString() ? `?${sp.toString()}` : "";
    return apiFetch<JournalEntryRecord[]>(`/api/v1/journal${qs}`);
  },

  createJournalEntry(
    payload: JournalEntryCreateRequest
  ): Promise<JournalEntryRecord> {
    return apiFetch<JournalEntryRecord>("/api/v1/journal", {
      method: "POST",
      body: payload,
    });
  },

  updateJournalEntry(
    entryId: string,
    payload: JournalEntryUpdateRequest
  ): Promise<JournalEntryRecord> {
    return apiFetch<JournalEntryRecord>(
      `/api/v1/journal/${encodeURIComponent(entryId)}`,
      {
        method: "PATCH",
        body: payload,
      }
    );
  },

  deleteJournalEntry(entryId: string): Promise<void> {
    return apiFetch<void>(`/api/v1/journal/${encodeURIComponent(entryId)}`, {
      method: "DELETE",
    });
  },

  // --- Quant Analytics & Backtesting ---
  getAnalytics(portfolioId: string): Promise<PortfolioAnalyticsResponse> {
    return apiFetch<PortfolioAnalyticsResponse>(
      `/api/v1/analytics/${encodeURIComponent(portfolioId)}`,
      { timeoutMs: 25000 }
    );
  },

  runBacktest(payload: BacktestRunRequest): Promise<BacktestRunResult> {
    return apiFetch<BacktestRunResult>("/api/v1/backtests/run", {
      method: "POST",
      body: payload,
      timeoutMs: 45000,
    });
  },

  listBacktests(): Promise<BacktestRunResult[]> {
    return apiFetch<BacktestRunResult[]>("/api/v1/backtests");
  },

  getBacktest(runId: string): Promise<BacktestRunResult> {
    return apiFetch<BacktestRunResult>(
      `/api/v1/backtests/${encodeURIComponent(runId)}`
    );
  },

  deleteBacktest(runId: string): Promise<void> {
    return apiFetch<void>(`/api/v1/backtests/${encodeURIComponent(runId)}`, {
      method: "DELETE",
    });
  },

  // --- Scanner, Watchlists & Alerts ---
  runScanner(payload: ScannerRequest): Promise<ScannerHit[]> {
    return apiFetch<ScannerHit[]>("/api/v1/scanner/run", {
      method: "POST",
      body: payload,
      timeoutMs: 35000,
    });
  },

  listWatchlists(includeQuotes = false): Promise<WatchlistRecord[]> {
    const qs = includeQuotes ? "?include_quotes=true" : "";
    return apiFetch<WatchlistRecord[]>(`/api/v1/watchlists${qs}`);
  },

  createWatchlist(payload: WatchlistCreateRequest): Promise<WatchlistRecord> {
    return apiFetch<WatchlistRecord>("/api/v1/watchlists", {
      method: "POST",
      body: payload,
    });
  },

  renameWatchlist(
    watchlistId: string,
    payload: WatchlistUpdateRequest
  ): Promise<WatchlistRecord> {
    return apiFetch<WatchlistRecord>(
      `/api/v1/watchlists/${encodeURIComponent(watchlistId)}`,
      {
        method: "PATCH",
        body: payload,
      }
    );
  },

  deleteWatchlist(watchlistId: string): Promise<void> {
    return apiFetch<void>(`/api/v1/watchlists/${encodeURIComponent(watchlistId)}`, {
      method: "DELETE",
    });
  },

  reorderWatchlist(
    watchlistId: string,
    payload: WatchlistReorderRequest
  ): Promise<WatchlistRecord> {
    return apiFetch<WatchlistRecord>(
      `/api/v1/watchlists/${encodeURIComponent(watchlistId)}/reorder`,
      {
        method: "PUT",
        body: payload,
      }
    );
  },

  addWatchlistItem(
    watchlistId: string,
    payload: WatchlistAddItemRequest
  ): Promise<WatchlistItemRecord | WatchlistRecord> {
    return apiFetch<WatchlistItemRecord | WatchlistRecord>(
      `/api/v1/watchlists/${encodeURIComponent(watchlistId)}/items`,
      {
        method: "POST",
        body: payload,
      }
    );
  },

  removeWatchlistItem(
    watchlistId: string,
    symbol: string,
    itemId?: string
  ): Promise<void> {
    if (itemId) {
      return apiFetch<void>(
        `/api/v1/watchlists/${encodeURIComponent(watchlistId)}/items?${new URLSearchParams({ item_id: itemId }).toString()}`,
        { method: "DELETE" }
      );
    }
    return apiFetch<void>(
      `/api/v1/watchlists/${encodeURIComponent(watchlistId)}/items/${encodeURIComponent(symbol)}`,
      { method: "DELETE" }
    );
  },

  listAlerts(): Promise<AlertRecord[]> {
    return apiFetch<AlertRecord[]>("/api/v1/alerts");
  },

  createAlert(payload: AlertCreateRequest): Promise<AlertRecord> {
    return apiFetch<AlertRecord>("/api/v1/alerts", {
      method: "POST",
      body: payload,
    });
  },

  deleteAlert(alertId: string): Promise<void> {
    return apiFetch<void>(`/api/v1/alerts/${encodeURIComponent(alertId)}`, {
      method: "DELETE",
    });
  },

  evaluateAlerts(): Promise<AlertEvaluationResponse> {
    return apiFetch<AlertEvaluationResponse>("/api/v1/alerts/evaluate", {
      method: "POST",
    });
  },

  // --- Grounded Read-Only AI Research Assistant ---
  queryAIAssistant(
    payload: AIAssistantQueryRequest
  ): Promise<AIAssistantQueryResponse> {
    return apiFetch<AIAssistantQueryResponse>("/api/v1/ai-assistant/query", {
      method: "POST",
      body: payload,
      timeoutMs: 30000,
    });
  },

  // --- AI Stock Analyst (legacy endpoint kept for compatibility) ---
  analyzeStock(payload: StockAnalysisRequest): Promise<StockAnalysisResponse> {
    return apiFetch<StockAnalysisResponse>("/api/v1/ai/stock-analysis", {
      method: "POST",
      body: payload,
      timeoutMs: 60000,
    });
  },

  // --- S&P1 AI Stock Analyst Screener (Nifty 500 OHLCV scan) ---
  runSp1Screener(
    payload: Sp1ScreenerRequest = {}
  ): Promise<Sp1ScreenerResponse> {
    return apiFetch<Sp1ScreenerResponse>("/api/v1/ai/sp1-screener", {
      method: "POST",
      body: payload,
      timeoutMs: 90000,
    });
  },

  // --- Daily Swing & Positional Screens (Tier 1: cached daily OHLCV) ---
  getScreensOverview(
    universe: Sp1UniverseId = "nifty500"
  ): Promise<ScreensOverviewResponse> {
    const qs = new URLSearchParams({ universe }).toString();
    return apiFetch<ScreensOverviewResponse>(`/api/v1/screens?${qs}`, {
      timeoutMs: 90000,
    });
  },

  getScreen(
    screenId: string,
    options: { universe?: Sp1UniverseId; limit?: number } = {}
  ): Promise<ScreenResultResponse> {
    const qs = new URLSearchParams({
      universe: options.universe ?? "nifty500",
      limit: String(options.limit ?? 150),
    }).toString();
    return apiFetch<ScreenResultResponse>(
      `/api/v1/screens/${encodeURIComponent(screenId)}?${qs}`,
      { timeoutMs: 90000 }
    );
  },

  getMorningBrief(
    universe: Sp1UniverseId = "nifty500"
  ): Promise<MorningBriefResponse> {
    const qs = new URLSearchParams({ universe }).toString();
    return apiFetch<MorningBriefResponse>(`/api/v1/screens/brief?${qs}`, {
      timeoutMs: 90000,
    });
  },

  compareStocks(
    symbols: string[],
    universe: Sp1UniverseId = "nifty500"
  ): Promise<CompareResponse> {
    const qs = new URLSearchParams({
      symbols: symbols.join(","),
      universe,
    }).toString();
    return apiFetch<CompareResponse>(`/api/v1/stocks/compare?${qs}`, {
      timeoutMs: 90000,
    });
  },

  getStockMetrics(
    symbol: string,
    universe: Sp1UniverseId = "nifty500"
  ): Promise<StockMetricsResponse> {
    const qs = new URLSearchParams({ universe }).toString();
    return apiFetch<StockMetricsResponse>(
      `/api/v1/stocks/${encodeURIComponent(symbol)}/metrics?${qs}`,
      { timeoutMs: 60000 }
    );
  },

  // --- Deterministic Swing & Positional Signals ---
  getSignal(
    symbol: string,
    mode: SignalMode = "swing",
    options: {
      exchange?: Exchange;
      refresh?: boolean;
      signal?: AbortSignal;
    } = {}
  ): Promise<SignalResponse> {
    const params = new URLSearchParams();
    params.set("mode", mode);
    if (options.exchange) params.set("exchange", options.exchange);
    if (options.refresh) params.set("refresh", "true");
    return apiFetch<SignalResponse>(
      `/api/v1/signal/${encodeURIComponent(symbol)}?${params.toString()}`,
      {
        method: "GET",
        timeoutMs: 60000,
        signal: options.signal,
      }
    );
  },

  // --- Dedicated Multi-User Accounts & Per-User Saved Preferences ---
  registerAccount(
    payload: AccountRegisterRequest
  ): Promise<AccountAuthResponse> {
    return apiFetch<AccountAuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: payload,
    });
  },

  loginAccount(payload: AccountLoginRequest): Promise<AccountAuthResponse> {
    return apiFetch<AccountAuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: payload,
    });
  },

  listLocalAccounts(): Promise<PublicAccountSummary[]> {
    return apiFetch<PublicAccountSummary[]>("/api/v1/auth/accounts");
  },

  changePassword(payload: PasswordChangeRequest): Promise<AccountAuthResponse> {
    return apiFetch<AccountAuthResponse>("/api/v1/auth/change-password", {
      method: "POST",
      body: payload,
    });
  },

  forgotPassword(payload: ForgotPasswordRequest): Promise<ForgotPasswordResponse> {
    return apiFetch<ForgotPasswordResponse>("/api/v1/auth/forgot-password", {
      method: "POST",
      body: payload,
    });
  },

  resetPassword(payload: ResetPasswordRequest): Promise<AccountAuthResponse> {
    return apiFetch<AccountAuthResponse>("/api/v1/auth/reset-password", {
      method: "POST",
      body: payload,
    });
  },

  getMe(): Promise<UserProfileSettingsResponse> {
    return apiFetch<UserProfileSettingsResponse>("/api/v1/auth/me");
  },

  getProfileSettings(): Promise<UserProfileSettingsResponse> {
    return apiFetch<UserProfileSettingsResponse>("/api/v1/profile/settings");
  },

  updateProfileSettings(
    payload: UserProfileSettingsUpdateRequest
  ): Promise<UserProfileSettingsResponse> {
    return apiFetch<UserProfileSettingsResponse>("/api/v1/profile/settings", {
      method: "PATCH",
      body: payload,
    });
  },

  exportAccountData(): Promise<Record<string, unknown>> {
    return apiFetch<Record<string, unknown>>("/api/v1/account/export", {
      timeoutMs: 30000,
    });
  },

  // --- Free-Tier Market Intelligence ---
  getGlobalMacro(refresh = false): Promise<GlobalMacroResponse> {
    const qs = refresh ? "?refresh=true" : "";
    return apiFetch<GlobalMacroResponse>(`/api/v1/market/global-macro${qs}`, {
      timeoutMs: 25000,
    });
  },

  getFiiDii(refresh = false): Promise<FiiDiiResponse> {
    const qs = refresh ? "?refresh=true" : "";
    return apiFetch<FiiDiiResponse>(`/api/v1/market/fii-dii${qs}`, {
      timeoutMs: 15000,
    });
  },

  getMarketNews(q = "", limit = 18, refresh = false): Promise<MarketNewsResponse> {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    params.set("limit", String(limit));
    if (refresh) params.set("refresh", "true");
    return apiFetch<MarketNewsResponse>(`/api/v1/market/news?${params.toString()}`, {
      timeoutMs: 15000,
    });
  },
};
