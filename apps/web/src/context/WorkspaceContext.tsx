"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, quantApi, subscribeColdStart } from "@/lib/api";
import {
  clearLocalAccountToken,
  consumeOAuthErrorFromUrl,
  DEFAULT_DEV_USER_ID,
  getLocalAccountToken,
  getLocalDevUserId,
  getSupabaseClient,
  isSupabaseConfigured,
  setLocalAccountToken,
  setLocalDevUserId,
} from "@/lib/supabase";
import {
  DEFAULT_USER_PREFERENCES,
  normalizeUserPreferences,
} from "@/lib/workspacePrefs";
import type {
  AccountLoginRequest,
  AccountRegisterRequest,
  AlertRecord,
  HealthStatus,
  MarketStatusInfo,
  PortfolioCreateRequest,
  PortfolioSummary,
  PublicAccountSummary,
  QuoteSnapshot,
  UserPreferences,
  UserProfileSettingsResponse,
} from "@/types/api";

export type ThemeMode = "dark" | "light" | "amoled";
export type AccountSessionKind = "SUPABASE" | "LOCAL_ACCOUNT" | "LOCAL_SANDBOX";

interface WorkspaceContextValue {
  theme: ThemeMode;
  toggleTheme: () => void;
  setTheme: (theme: ThemeMode) => void;
  explainMode: boolean;
  setExplainMode: (enabled: boolean) => void;
  toggleExplainMode: () => void;
  portfolios: PortfolioSummary[];
  activePortfolioId: string;
  activePortfolio: PortfolioSummary | null;
  setActivePortfolioId: (id: string) => void;
  portfoliosLoading: boolean;
  portfoliosError: string | null;
  refreshPortfolios: (preferredDefaultId?: string | null) => Promise<PortfolioSummary[]>;
  createPortfolio: (payload: PortfolioCreateRequest) => Promise<PortfolioSummary>;
  health: HealthStatus | null;
  healthLoading: boolean;
  engineWaking: boolean;
  engineError: string | null;
  refreshHealth: () => Promise<void>;
  authMode: "SUPABASE" | "LOCAL_SANDBOX";
  accountSessionKind: AccountSessionKind;
  isSignedIn: boolean;
  userEmail: string | null;
  profile: UserProfileSettingsResponse | null;
  preferences: UserPreferences;
  prefsSaving: boolean;
  prefsSavedAt: string | null;
  prefsError: string | null;
  updatePreferences: (
    patch: Partial<UserPreferences>,
    options?: { displayName?: string }
  ) => Promise<{ ok: boolean; error?: string }>;
  resetPreferences: () => Promise<{ ok: boolean; error?: string }>;
  refreshProfile: () => Promise<UserProfileSettingsResponse | null>;
  devUserId: string;
  updateDevUserId: (id: string) => void;
  localAccounts: PublicAccountSummary[];
  refreshLocalAccounts: () => Promise<void>;
  registerLocalAccount: (payload: AccountRegisterRequest) => Promise<void>;
  loginLocalAccount: (payload: AccountLoginRequest) => Promise<void>;
  authModalOpen: boolean;
  authModalMode: "SIGNIN" | "SIGNUP";
  authModalError: string | null;
  clearAuthModalError: () => void;
  openAuthModal: (mode?: "SIGNIN" | "SIGNUP") => void;
  setAuthModalOpen: (open: boolean) => void;
  signOut: () => Promise<void>;
  benchmarkQuote: QuoteSnapshot | null;
  marketStatus: MarketStatusInfo | null;
  refreshMarketStatus: () => Promise<void>;
  alerts: AlertRecord[];
  refreshAlerts: () => Promise<void>;
}

const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined);

const ACTIVE_PORTFOLIO_PREFIX = "nse_quantlab_active_portfolio_";
const THEME_STORAGE_KEY = "nse_quantlab_theme";
const AMOLED_STORAGE_KEY = "nse_quantlab_amoled";

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [preferences, setPreferences] = useState<UserPreferences>(
    DEFAULT_USER_PREFERENCES
  );
  const [profile, setProfile] = useState<UserProfileSettingsResponse | null>(null);
  const [prefsSaving, setPrefsSaving] = useState<boolean>(false);
  const [prefsSavedAt, setPrefsSavedAt] = useState<string | null>(null);
  const [prefsError, setPrefsError] = useState<string | null>(null);

  const [amoledEnabled, setAmoledEnabled] = useState<boolean>(false);
  const [portfolios, setPortfolios] = useState<PortfolioSummary[]>([]);
  const [activePortfolioId, setActivePortfolioIdState] = useState<string>("");
  const [portfoliosLoading, setPortfoliosLoading] = useState<boolean>(true);
  const [portfoliosError, setPortfoliosError] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState<boolean>(true);
  const [engineWaking, setEngineWaking] = useState<boolean>(false);
  const [engineError, setEngineError] = useState<string | null>(null);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [devUserId, setDevUserId] = useState<string>(DEFAULT_DEV_USER_ID);
  const [hasLocalToken, setHasLocalToken] = useState<boolean>(false);
  const [localAccounts, setLocalAccounts] = useState<PublicAccountSummary[]>([]);
  const [authModalOpen, setAuthModalOpen] = useState<boolean>(false);
  const [authModalMode, setAuthModalMode] = useState<"SIGNIN" | "SIGNUP">("SIGNIN");
  const [authModalError, setAuthModalError] = useState<string | null>(null);

  const openAuthModal = useCallback((mode: "SIGNIN" | "SIGNUP" = "SIGNIN") => {
    setAuthModalMode(mode);
    setAuthModalOpen(true);
  }, []);

  const clearAuthModalError = useCallback(() => {
    setAuthModalError(null);
  }, []);
  const [benchmarkQuote, setBenchmarkQuote] = useState<QuoteSnapshot | null>(null);
  const [marketStatus, setMarketStatus] = useState<MarketStatusInfo | null>(null);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);

  const prefsRef = useRef<UserPreferences>(preferences);
  const profileRef = useRef<UserProfileSettingsResponse | null>(profile);
  const persistSeqRef = useRef<number>(0);
  const lastSupabaseUserIdRef = useRef<string | null>(null);
  prefsRef.current = preferences;
  profileRef.current = profile;

  const supabaseEnabled = isSupabaseConfigured();
  const authMode: "SUPABASE" | "LOCAL_SANDBOX" = supabaseEnabled
    ? "SUPABASE"
    : "LOCAL_SANDBOX";

  const accountSessionKind: AccountSessionKind = supabaseEnabled
    ? "SUPABASE"
    : hasLocalToken
      ? "LOCAL_ACCOUNT"
      : "LOCAL_SANDBOX";
  const isSignedIn = supabaseEnabled ? Boolean(userEmail) : hasLocalToken;

  const applyThemeClass = useCallback((next: ThemeMode) => {
    if (typeof window !== "undefined") {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
      window.localStorage.setItem(AMOLED_STORAGE_KEY, next === "amoled" ? "1" : "0");
    }
    if (typeof document === "undefined") return;
    const html = document.documentElement;
    html.classList.remove("dark", "light", "amoled");
    if (next === "amoled") {
      // Keep Tailwind `dark:` variants active alongside pure-black AMOLED variables.
      html.classList.add("dark", "amoled");
    } else {
      html.classList.add(next);
    }
  }, []);

  const refreshLocalAccounts = useCallback(async () => {
    if (supabaseEnabled) {
      setLocalAccounts([]);
      return;
    }
    try {
      const accounts = await quantApi.listLocalAccounts();
      setLocalAccounts(accounts);
    } catch {
      /* non-fatal */
    }
  }, [supabaseEnabled]);

  const refreshHealth = useCallback(async () => {
    setHealthLoading(true);
    try {
      const status = await quantApi.health();
      setHealth(status);
      setEngineError(null);
    } catch (err) {
      setEngineError(
        err instanceof Error
          ? err.message
          : "Quant Engine unreachable. Start FastAPI on port 8000."
      );
    } finally {
      setHealthLoading(false);
    }
  }, []);

  const refreshProfile = useCallback(async (): Promise<UserProfileSettingsResponse | null> => {
    try {
      const fetched = await quantApi.getProfileSettings();
      const normalized = normalizeUserPreferences(fetched.preferences);
      setProfile({ ...fetched, preferences: normalized });
      setPreferences(normalized);
      const savedAmoled =
        typeof window !== "undefined" &&
        window.localStorage.getItem(AMOLED_STORAGE_KEY) === "1";
      applyThemeClass(savedAmoled && normalized.theme === "dark" ? "amoled" : normalized.theme);
      if (fetched.email) {
        setUserEmail(fetched.email);
      }
      setPrefsError(null);
      return { ...fetched, preferences: normalized };
    } catch (err) {
      if (err instanceof ApiError && err.code === "UNAUTHORIZED" && getLocalAccountToken()) {
        clearLocalAccountToken();
        setHasLocalToken(false);
        setUserEmail(null);
        setProfile(null);
        try {
          const fallback = await quantApi.getProfileSettings();
          const normalized = normalizeUserPreferences(fallback.preferences);
          setProfile({ ...fallback, preferences: normalized });
          setPreferences(normalized);
          applyThemeClass(normalized.theme);
          return { ...fallback, preferences: normalized };
        } catch {
          return null;
        }
      }
      return null;
    }
  }, [applyThemeClass]);

  const refreshPortfolios = useCallback(
    async (preferredDefaultId?: string | null): Promise<PortfolioSummary[]> => {
      setPortfoliosLoading(true);
      try {
        const list = await quantApi.listPortfolios();
        setPortfolios(list);
        setPortfoliosError(null);
        const uid = profileRef.current?.user_id || getLocalDevUserId();
        const savedId =
          typeof window !== "undefined"
            ? window.localStorage.getItem(`${ACTIVE_PORTFOLIO_PREFIX}${uid}`)
            : null;
        const targetPref =
          preferredDefaultId ?? prefsRef.current.default_portfolio_id ?? savedId;

        setActivePortfolioIdState((prev) => {
          if (prev && list.some((p) => p.id === prev)) return prev;
          if (targetPref && list.some((p) => p.id === targetPref)) return targetPref;
          const firstId = list[0]?.id ?? "";
          if (firstId && typeof window !== "undefined") {
            window.localStorage.setItem(`${ACTIVE_PORTFOLIO_PREFIX}${uid}`, firstId);
          }
          return firstId;
        });
        return list;
      } catch (err) {
        if (err instanceof ApiError && err.code === "UNAUTHORIZED") {
          setPortfolios([]);
          setActivePortfolioIdState("");
        }
        setPortfoliosError(
          err instanceof Error ? err.message : "Failed to load portfolios."
        );
        return [];
      } finally {
        setPortfoliosLoading(false);
      }
    },
    []
  );

  const refreshAlerts = useCallback(async () => {
    try {
      const list = await quantApi.listAlerts();
      setAlerts(list);
    } catch {
      /* non-fatal alerts poll */
    }
  }, []);

  const persistToAccount = useCallback(
    async (
      nextPrefs: UserPreferences,
      displayName?: string
    ): Promise<{ ok: boolean; error?: string }> => {
      const seq = ++persistSeqRef.current;
      setPrefsSaving(true);
      setPrefsError(null);
      try {
        const updated = await quantApi.updateProfileSettings({
          display_name: displayName ?? profileRef.current?.display_name ?? undefined,
          preferences: nextPrefs,
        });
        if (seq !== persistSeqRef.current) {
          return { ok: true };
        }
        const normalized = normalizeUserPreferences(updated.preferences);
        setProfile({ ...updated, preferences: normalized });
        setPreferences(normalized);
        setPrefsSavedAt(new Date().toISOString());
        return { ok: true };
      } catch (err) {
        const msg =
          err instanceof Error ? err.message : "Failed to save workspace settings.";
        if (seq === persistSeqRef.current) {
          setPrefsError(msg);
        }
        return { ok: false, error: msg };
      } finally {
        if (seq === persistSeqRef.current) {
          setPrefsSaving(false);
        }
      }
    },
    []
  );

  const updatePreferences = useCallback(
    async (
      patch: Partial<UserPreferences>,
      options?: { displayName?: string }
    ): Promise<{ ok: boolean; error?: string }> => {
      const next = normalizeUserPreferences({
        ...prefsRef.current,
        ...patch,
      });
      setPreferences(next);
      if (patch.theme && !amoledEnabled) {
        applyThemeClass(next.theme);
      }
      if (options?.displayName && profileRef.current) {
        setProfile({
          ...profileRef.current,
          display_name: options.displayName,
          preferences: next,
        });
      }
      return persistToAccount(next, options?.displayName);
    },
    [amoledEnabled, applyThemeClass, persistToAccount]
  );

  const resetPreferences = useCallback(async (): Promise<{ ok: boolean; error?: string }> => {
    const next = normalizeUserPreferences({
      ...DEFAULT_USER_PREFERENCES,
      default_portfolio_id: prefsRef.current.default_portfolio_id ?? null,
    });
    setPreferences(next);
    applyThemeClass(next.theme);
    return persistToAccount(next);
  }, [applyThemeClass, persistToAccount]);

  const setTheme = useCallback(
    (nextTheme: ThemeMode) => {
      const isAmoled = nextTheme === "amoled";
      setAmoledEnabled(isAmoled);
      applyThemeClass(nextTheme);
      const backendTheme: "light" | "dark" = nextTheme === "light" ? "light" : "dark";
      // Persist backend light/dark without clobbering local AMOLED class
      setPreferences((prev) => normalizeUserPreferences({ ...prev, theme: backendTheme }));
      void persistToAccount(
        normalizeUserPreferences({ ...prefsRef.current, theme: backendTheme })
      );
    },
    [applyThemeClass, persistToAccount]
  );

  const toggleTheme = useCallback(() => {
    const current: ThemeMode = amoledEnabled
      ? "amoled"
      : prefsRef.current.theme === "dark"
        ? "dark"
        : "light";
    const next: ThemeMode =
      current === "light" ? "dark" : current === "dark" ? "amoled" : "light";
    setTheme(next);
  }, [amoledEnabled, setTheme]);

  const setExplainMode = useCallback(
    (enabled: boolean) => {
      void updatePreferences({ beginner_explain_mode: enabled });
    },
    [updatePreferences]
  );

  const toggleExplainMode = useCallback(() => {
    setExplainMode(!prefsRef.current.beginner_explain_mode);
  }, [setExplainMode]);

  const setActivePortfolioId = useCallback(
    (id: string) => {
      setActivePortfolioIdState(id);
      const uid = profileRef.current?.user_id || getLocalDevUserId();
      if (typeof window !== "undefined" && id) {
        window.localStorage.setItem(`${ACTIVE_PORTFOLIO_PREFIX}${uid}`, id);
      }
      if (id && id !== prefsRef.current.default_portfolio_id) {
        void updatePreferences({ default_portfolio_id: id });
      }
    },
    [updatePreferences]
  );

  const createPortfolio = useCallback(
    async (payload: PortfolioCreateRequest): Promise<PortfolioSummary> => {
      const created = await quantApi.createPortfolio(payload);
      await refreshPortfolios(created.id);
      setActivePortfolioId(created.id);
      return created;
    },
    [refreshPortfolios, setActivePortfolioId]
  );

  const hydrateAfterAccountSwitch = useCallback(async () => {
    setActivePortfolioIdState("");
    const prof = await refreshProfile();
    await Promise.all([
      refreshPortfolios(prof?.preferences.default_portfolio_id ?? null),
      refreshLocalAccounts(),
      refreshAlerts(),
    ]);
  }, [refreshAlerts, refreshLocalAccounts, refreshPortfolios, refreshProfile]);

  const registerLocalAccount = useCallback(
    async (payload: AccountRegisterRequest) => {
      const res = await quantApi.registerAccount(payload);
      setLocalAccountToken(res.access_token);
      setHasLocalToken(true);
      const normalized = normalizeUserPreferences(res.user.preferences);
      setProfile({ ...res.user, preferences: normalized });
      setPreferences(normalized);
      setUserEmail(res.user.email ?? null);
      applyThemeClass(normalized.theme);
      setActivePortfolioIdState("");
      await Promise.all([
        refreshPortfolios(normalized.default_portfolio_id ?? null),
        refreshLocalAccounts(),
      ]);
      setPrefsSavedAt(new Date().toISOString());
    },
    [applyThemeClass, refreshLocalAccounts, refreshPortfolios]
  );

  const loginLocalAccount = useCallback(
    async (payload: AccountLoginRequest) => {
      const res = await quantApi.loginAccount(payload);
      setLocalAccountToken(res.access_token);
      setHasLocalToken(true);
      const normalized = normalizeUserPreferences(res.user.preferences);
      setProfile({ ...res.user, preferences: normalized });
      setPreferences(normalized);
      setUserEmail(res.user.email ?? null);
      applyThemeClass(normalized.theme);
      setActivePortfolioIdState("");
      await Promise.all([
        refreshPortfolios(normalized.default_portfolio_id ?? null),
        refreshLocalAccounts(),
      ]);
    },
    [applyThemeClass, refreshLocalAccounts, refreshPortfolios]
  );

  const updateDevUserId = useCallback(
    (id: string) => {
      clearLocalAccountToken();
      setHasLocalToken(false);
      setLocalDevUserId(id);
      setDevUserId(getLocalDevUserId());
      setUserEmail(null);
      void hydrateAfterAccountSwitch();
    },
    [hydrateAfterAccountSwitch]
  );

  const signOut = useCallback(async () => {
    const client = getSupabaseClient();
    if (client) {
      await client.auth.signOut();
      setUserEmail(null);
      setProfile(null);
      setPreferences(DEFAULT_USER_PREFERENCES);
      applyThemeClass("light");
      setPortfolios([]);
      setActivePortfolioIdState("");
      return;
    }
    clearLocalAccountToken();
    setHasLocalToken(false);
    setUserEmail(null);
    await hydrateAfterAccountSwitch();
  }, [applyThemeClass, hydrateAfterAccountSwitch]);

  const refreshMarketStatus = useCallback(async () => {
    const ex = prefsRef.current.preferred_market === "BSE" ? "BSE" : "NSE";
    try {
      const st = await quantApi.getMarketStatus(ex);
      setMarketStatus(st);
    } catch {
      /* non-fatal status check */
    }
  }, []);

  const refreshBenchmark = useCallback(async () => {
    const isBse = prefsRef.current.preferred_market === "BSE";
    const symbol = isBse ? "^BSESN" : "^NSEI";
    const exchange = isBse ? "BSE" : "NSE";
    try {
      const q = await quantApi.getQuote(symbol, exchange);
      setBenchmarkQuote(q);
    } catch {
      try {
        const qFallback = await quantApi.getQuote("RELIANCE", "NSE");
        setBenchmarkQuote(qFallback);
      } catch {
        /* non-fatal header telemetry */
      }
    }
  }, []);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setDevUserId(getLocalDevUserId());
      setHasLocalToken(Boolean(getLocalAccountToken()));
      const cachedTheme = window.localStorage.getItem(THEME_STORAGE_KEY);
      if (cachedTheme === "amoled") {
        setAmoledEnabled(true);
        setPreferences((prev) => ({ ...prev, theme: "dark" }));
        applyThemeClass("amoled");
      } else if (cachedTheme === "light" || cachedTheme === "dark") {
        setAmoledEnabled(false);
        setPreferences((prev) => ({ ...prev, theme: cachedTheme }));
        applyThemeClass(cachedTheme);
      } else {
        setAmoledEnabled(false);
        applyThemeClass("light");
      }

      const oauthErr = consumeOAuthErrorFromUrl();
      if (oauthErr) {
        setAuthModalError(oauthErr);
        setAuthModalMode("SIGNIN");
        setAuthModalOpen(true);
      }
    } else {
      applyThemeClass("light");
    }

    const unsubscribeColdStart = subscribeColdStart((waking) => {
      setEngineWaking(waking);
    });

    const sb = getSupabaseClient();
    let subCleanup: (() => void) | undefined;
    if (sb) {
      sb.auth.getUser().then(({ data }) => {
        lastSupabaseUserIdRef.current = data.user?.id ?? null;
        setUserEmail(data.user?.email ?? null);
      });
      const { data: authListener } = sb.auth.onAuthStateChange((event, session) => {
        if (event === "INITIAL_SESSION" || event === "TOKEN_REFRESHED") {
          setUserEmail(session?.user?.email ?? null);
          return;
        }
        const nextUid = session?.user?.id ?? null;
        setUserEmail(session?.user?.email ?? null);
        if (
          event === "SIGNED_IN" ||
          event === "SIGNED_OUT" ||
          nextUid !== lastSupabaseUserIdRef.current
        ) {
          lastSupabaseUserIdRef.current = nextUid;
          void hydrateAfterAccountSwitch();
        }
      });
      subCleanup = () => authListener.subscription.unsubscribe();
    }

    void refreshHealth();
    void refreshLocalAccounts();
    void refreshMarketStatus();
    void refreshAlerts();
    void refreshBenchmark();
    void (async () => {
      const prof = await refreshProfile();
      await refreshPortfolios(prof?.preferences.default_portfolio_id ?? null);
    })();

    const statusTimer = window.setInterval(() => {
      void refreshMarketStatus();
    }, 60_000);

    return () => {
      window.clearInterval(statusTimer);
      unsubscribeColdStart();
      if (subCleanup) subCleanup();
    };
  }, [
    applyThemeClass,
    hydrateAfterAccountSwitch,
    refreshAlerts,
    refreshBenchmark,
    refreshHealth,
    refreshLocalAccounts,
    refreshMarketStatus,
    refreshPortfolios,
    refreshProfile,
  ]);

  useEffect(() => {
    void refreshMarketStatus();
    void refreshBenchmark();
  }, [preferences.preferred_market, refreshBenchmark, refreshMarketStatus]);

  useEffect(() => {
    if (healthLoading || (health && !engineError)) return;
    const retryTimer = window.setInterval(() => {
      void refreshHealth();
    }, 30_000);
    return () => window.clearInterval(retryTimer);
  }, [engineError, health, healthLoading, refreshHealth]);

  useEffect(() => {
    const intervalSec = Number(preferences.data_refresh_seconds ?? 30);
    if (!Number.isFinite(intervalSec) || intervalSec <= 0) return;
    const ms = Math.max(15, intervalSec) * 1000;
    const timer = window.setInterval(() => {
      void refreshBenchmark();
      if (preferences.notifications_enabled !== false) {
        void refreshAlerts();
      }
    }, ms);
    return () => window.clearInterval(timer);
  }, [
    preferences.data_refresh_seconds,
    preferences.notifications_enabled,
    refreshAlerts,
    refreshBenchmark,
  ]);

  const activePortfolio = useMemo(
    () => portfolios.find((p) => p.id === activePortfolioId) ?? null,
    [portfolios, activePortfolioId]
  );

  const activeTheme: ThemeMode = amoledEnabled
    ? "amoled"
    : preferences.theme === "dark"
      ? "dark"
      : "light";

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      theme: activeTheme,
      toggleTheme,
      setTheme,
      explainMode: preferences.beginner_explain_mode,
      setExplainMode,
      toggleExplainMode,
      portfolios,
      activePortfolioId,
      activePortfolio,
      setActivePortfolioId,
      portfoliosLoading,
      portfoliosError,
      refreshPortfolios,
      createPortfolio,
      health,
      healthLoading,
      engineWaking,
      engineError,
      refreshHealth,
      authMode,
      accountSessionKind,
      isSignedIn,
      userEmail,
      profile,
      preferences,
      prefsSaving,
      prefsSavedAt,
      prefsError,
      updatePreferences,
      resetPreferences,
      refreshProfile,
      devUserId,
      updateDevUserId,
      localAccounts,
      refreshLocalAccounts,
      registerLocalAccount,
      loginLocalAccount,
      authModalOpen,
      authModalMode,
      authModalError,
      clearAuthModalError,
      openAuthModal,
      setAuthModalOpen,
      signOut,
      benchmarkQuote,
      marketStatus,
      refreshMarketStatus,
      alerts,
      refreshAlerts,
    }),
    [
      activeTheme,
      preferences,
      toggleTheme,
      setTheme,
      setExplainMode,
      toggleExplainMode,
      portfolios,
      activePortfolioId,
      activePortfolio,
      setActivePortfolioId,
      portfoliosLoading,
      portfoliosError,
      refreshPortfolios,
      createPortfolio,
      health,
      healthLoading,
      engineWaking,
      engineError,
      refreshHealth,
      authMode,
      accountSessionKind,
      isSignedIn,
      userEmail,
      profile,
      prefsSaving,
      prefsSavedAt,
      prefsError,
      updatePreferences,
      resetPreferences,
      refreshProfile,
      devUserId,
      updateDevUserId,
      localAccounts,
      refreshLocalAccounts,
      registerLocalAccount,
      loginLocalAccount,
      authModalOpen,
      authModalMode,
      authModalError,
      clearAuthModalError,
      openAuthModal,
      signOut,
      benchmarkQuote,
      marketStatus,
      refreshMarketStatus,
      alerts,
      refreshAlerts,
    ]
  );

  return (
    <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
  );
}

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used inside <WorkspaceProvider>");
  }
  return ctx;
}
