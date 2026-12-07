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
import { quantApi, subscribeColdStart } from "@/lib/api";
import {
  clearLocalAccountToken,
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

export type ThemeMode = "dark" | "light";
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
  refreshPortfolios: () => Promise<PortfolioSummary[]>;
  createPortfolio: (payload: PortfolioCreateRequest) => Promise<PortfolioSummary>;
  health: HealthStatus | null;
  healthLoading: boolean;
  engineWaking: boolean;
  engineError: string | null;
  refreshHealth: () => Promise<void>;
  authMode: "SUPABASE" | "LOCAL_SANDBOX";
  accountSessionKind: AccountSessionKind;
  userEmail: string | null;
  profile: UserProfileSettingsResponse | null;
  preferences: UserPreferences;
  prefsSaving: boolean;
  prefsSavedAt: string | null;
  updatePreferences: (
    patch: Partial<UserPreferences>,
    options?: { displayName?: string }
  ) => Promise<void>;
  resetPreferences: () => Promise<void>;
  refreshProfile: () => Promise<UserProfileSettingsResponse | null>;
  devUserId: string;
  updateDevUserId: (id: string) => void;
  localAccounts: PublicAccountSummary[];
  refreshLocalAccounts: () => Promise<void>;
  registerLocalAccount: (payload: AccountRegisterRequest) => Promise<void>;
  loginLocalAccount: (payload: AccountLoginRequest) => Promise<void>;
  authModalOpen: boolean;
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

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [preferences, setPreferences] = useState<UserPreferences>(
    DEFAULT_USER_PREFERENCES
  );
  const [profile, setProfile] = useState<UserProfileSettingsResponse | null>(null);
  const [prefsSaving, setPrefsSaving] = useState<boolean>(false);
  const [prefsSavedAt, setPrefsSavedAt] = useState<string | null>(null);

  const [portfolios, setPortfolios] = useState<PortfolioSummary[]>([]);
  const [activePortfolioId, setActivePortfolioIdState] = useState<string>("");
  const [portfoliosLoading, setPortfoliosLoading] = useState<boolean>(true);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState<boolean>(true);
  const [engineWaking, setEngineWaking] = useState<boolean>(false);
  const [engineError, setEngineError] = useState<string | null>(null);
  const [userEmail, setUserEmail] = useState<string | null>(null);
  const [devUserId, setDevUserId] = useState<string>(DEFAULT_DEV_USER_ID);
  const [hasLocalToken, setHasLocalToken] = useState<boolean>(false);
  const [localAccounts, setLocalAccounts] = useState<PublicAccountSummary[]>([]);
  const [authModalOpen, setAuthModalOpen] = useState<boolean>(false);
  const [benchmarkQuote, setBenchmarkQuote] = useState<QuoteSnapshot | null>(null);
  const [marketStatus, setMarketStatus] = useState<MarketStatusInfo | null>(null);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);

  const prefsRef = useRef<UserPreferences>(preferences);
  const profileRef = useRef<UserProfileSettingsResponse | null>(profile);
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

  const applyThemeClass = useCallback((next: ThemeMode) => {
    if (typeof document === "undefined") return;
    const html = document.documentElement;
    html.classList.remove("dark", "light");
    html.classList.add(next);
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
      applyThemeClass(normalized.theme);
      if (fetched.email) {
        setUserEmail(fetched.email);
      }
      return { ...fetched, preferences: normalized };
    } catch {
      return null;
    }
  }, [applyThemeClass]);

  const refreshPortfolios = useCallback(
    async (preferredDefaultId?: string | null): Promise<PortfolioSummary[]> => {
      setPortfoliosLoading(true);
      try {
        const list = await quantApi.listPortfolios();
        setPortfolios(list);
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
      } catch {
        setPortfolios([]);
        return [];
      } finally {
        setPortfoliosLoading(false);
      }
    },
    []
  );

  const persistToAccount = useCallback(
    async (nextPrefs: UserPreferences, displayName?: string) => {
      setPrefsSaving(true);
      try {
        const updated = await quantApi.updateProfileSettings({
          display_name: displayName ?? profileRef.current?.display_name ?? undefined,
          preferences: nextPrefs,
        });
        const normalized = normalizeUserPreferences(updated.preferences);
        setProfile({ ...updated, preferences: normalized });
        setPreferences(normalized);
        setPrefsSavedAt(new Date().toISOString());
      } catch {
        /* keep optimistic local UI state if backend is temporarily unreachable */
      } finally {
        setPrefsSaving(false);
      }
    },
    []
  );

  const updatePreferences = useCallback(
    async (
      patch: Partial<UserPreferences>,
      options?: { displayName?: string }
    ) => {
      const next = normalizeUserPreferences({
        ...prefsRef.current,
        ...patch,
      });
      setPreferences(next);
      if (patch.theme) {
        applyThemeClass(next.theme);
      }
      if (options?.displayName && profileRef.current) {
        setProfile({
          ...profileRef.current,
          display_name: options.displayName,
          preferences: next,
        });
      }
      await persistToAccount(next, options?.displayName);
    },
    [applyThemeClass, persistToAccount]
  );

  const resetPreferences = useCallback(async () => {
    const next = normalizeUserPreferences({
      ...DEFAULT_USER_PREFERENCES,
      default_portfolio_id: prefsRef.current.default_portfolio_id ?? null,
    });
    setPreferences(next);
    applyThemeClass(next.theme);
    await persistToAccount(next);
  }, [applyThemeClass, persistToAccount]);

  const setTheme = useCallback(
    (nextTheme: ThemeMode) => {
      void updatePreferences({ theme: nextTheme });
    },
    [updatePreferences]
  );

  const toggleTheme = useCallback(() => {
    setTheme(prefsRef.current.theme === "dark" ? "light" : "dark");
  }, [setTheme]);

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
    await refreshPortfolios(prof?.preferences.default_portfolio_id ?? null);
    await refreshLocalAccounts();
  }, [refreshLocalAccounts, refreshPortfolios, refreshProfile]);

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
      applyThemeClass("dark");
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
    try {
      const st = await quantApi.getMarketStatus("NSE");
      setMarketStatus(st);
    } catch {
      /* non-fatal status check */
    }
  }, []);

  const refreshAlerts = useCallback(async () => {
    try {
      const list = await quantApi.listAlerts();
      setAlerts(list);
    } catch {
      /* non-fatal alerts poll */
    }
  }, []);

  useEffect(() => {
    if (typeof window !== "undefined") {
      setDevUserId(getLocalDevUserId());
      setHasLocalToken(Boolean(getLocalAccountToken()));
    }
    applyThemeClass("dark");

    const unsubscribeColdStart = subscribeColdStart((waking) => {
      setEngineWaking(waking);
    });

    const sb = getSupabaseClient();
    let subCleanup: (() => void) | undefined;
    if (sb) {
      sb.auth.getUser().then(({ data }) => {
        setUserEmail(data.user?.email ?? null);
      });
      const { data: authListener } = sb.auth.onAuthStateChange((_event, session) => {
        setUserEmail(session?.user?.email ?? null);
        void hydrateAfterAccountSwitch();
      });
      subCleanup = () => authListener.subscription.unsubscribe();
    }

    void refreshHealth();
    void refreshLocalAccounts();
    void refreshMarketStatus();
    void refreshAlerts();
    void (async () => {
      const prof = await refreshProfile();
      await refreshPortfolios(prof?.preferences.default_portfolio_id ?? null);
    })();

    quantApi
      .getQuote("^NSEI", "NSE")
      .then((q) => setBenchmarkQuote(q))
      .catch(() => {
        quantApi
          .getQuote("RELIANCE", "NSE")
          .then((q) => setBenchmarkQuote(q))
          .catch(() => {
            /* non-fatal header telemetry */
          });
      });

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
    refreshHealth,
    refreshLocalAccounts,
    refreshMarketStatus,
    refreshPortfolios,
    refreshProfile,
  ]);

  const activePortfolio = useMemo(
    () => portfolios.find((p) => p.id === activePortfolioId) ?? null,
    [portfolios, activePortfolioId]
  );

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      theme: preferences.theme,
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
      refreshPortfolios,
      createPortfolio,
      health,
      healthLoading,
      engineWaking,
      engineError,
      refreshHealth,
      authMode,
      accountSessionKind,
      userEmail,
      profile,
      preferences,
      prefsSaving,
      prefsSavedAt,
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
      setAuthModalOpen,
      signOut,
      benchmarkQuote,
      marketStatus,
      refreshMarketStatus,
      alerts,
      refreshAlerts,
    }),
    [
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
      refreshPortfolios,
      createPortfolio,
      health,
      healthLoading,
      engineWaking,
      engineError,
      refreshHealth,
      authMode,
      accountSessionKind,
      userEmail,
      profile,
      prefsSaving,
      prefsSavedAt,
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
