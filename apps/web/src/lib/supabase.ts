import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL ?? "";
const SUPABASE_ANON_KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY ?? "";

export const DEFAULT_DEV_USER_ID = "00000000-0000-4000-8000-000000000001";
const DEV_USER_STORAGE_KEY = "nse_quantlab_dev_user_id";
const LOCAL_ACCOUNT_TOKEN_KEY = "nse_quantlab_local_access_token";
const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export function isValidUuid(value: string | null | undefined): boolean {
  return Boolean(value && UUID_RE.test(value.trim()));
}

/**
 * Returns true only when real Supabase credentials are configured in env.
 * Prevents placeholder URLs from blocking local ₹0 sandbox usage.
 */
export function isSupabaseConfigured(): boolean {
  if (!SUPABASE_URL || !SUPABASE_ANON_KEY) return false;
  if (
    SUPABASE_URL.includes("your-project-ref") ||
    SUPABASE_ANON_KEY.includes("your-supabase-anon-key")
  ) {
    return false;
  }
  return SUPABASE_URL.startsWith("https://") || SUPABASE_URL.startsWith("http://");
}

let cachedClient: SupabaseClient | null = null;

export function getSupabaseClient(): SupabaseClient | null {
  if (!isSupabaseConfigured()) return null;
  if (!cachedClient) {
    cachedClient = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
      },
    });
  }
  return cachedClient;
}

export async function getSupabaseAccessToken(): Promise<string | null> {
  const client = getSupabaseClient();
  if (!client) return null;
  try {
    const { data } = await client.auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return null;
  }
}

export function getLocalDevUserId(): string {
  if (typeof window === "undefined") return DEFAULT_DEV_USER_ID;
  const saved = window.localStorage.getItem(DEV_USER_STORAGE_KEY);
  return saved && isValidUuid(saved) ? saved.trim() : DEFAULT_DEV_USER_ID;
}

export function setLocalDevUserId(userId: string): void {
  if (typeof window === "undefined") return;
  const trimmed = userId.trim();
  const cleaned = isValidUuid(trimmed) ? trimmed : DEFAULT_DEV_USER_ID;
  window.localStorage.setItem(DEV_USER_STORAGE_KEY, cleaned);
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function isValidEmail(value: string): boolean {
  return EMAIL_RE.test(value.trim());
}

/**
 * Convert raw Supabase / OAuth error messages into clear, user-friendly text.
 */
export function mapAuthErrorMessage(raw: string | null | undefined): string {
  const msg = (raw ?? "").trim();
  if (!msg) return "Authentication failed. Please try again.";
  const lower = msg.toLowerCase();
  if (lower.includes("provider is not enabled") || lower.includes("unsupported provider")) {
    return "Google sign-in is not enabled yet. Please enable the Google provider in Supabase Dashboard → Authentication → Providers → Google, or sign in with Email.";
  }
  if (lower.includes("invalid login credentials")) {
    return "Incorrect email or password. Please check and try again.";
  }
  if (lower.includes("email not confirmed")) {
    return "Please confirm your email address first using the link sent to your inbox.";
  }
  if (lower.includes("user already registered") || lower.includes("already been registered")) {
    return "An account with this email already exists. Try signing in instead.";
  }
  if (lower.includes("unable to validate email address")) {
    return "Please enter a valid email address (for example, name@example.com).";
  }
  if (lower.includes("password should be at least")) {
    return "Password must be at least 6 characters long.";
  }
  if (lower.includes("rate limit") || lower.includes("too many requests")) {
    return "Too many attempts. Please wait a minute and try again.";
  }
  return msg;
}

/**
 * Read any OAuth callback error returned by Supabase in the URL query or hash,
 * and clear it from the address bar so it doesn't persist across refreshes.
 */
export function consumeOAuthErrorFromUrl(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const url = new URL(window.location.href);
    const hashRaw = url.hash.startsWith("#") ? url.hash.slice(1) : url.hash;
    const hashParams = new URLSearchParams(hashRaw);
    const rawError =
      url.searchParams.get("error_description") ||
      hashParams.get("error_description") ||
      url.searchParams.get("error") ||
      hashParams.get("error");
    if (!rawError) return null;

    // Clean error params from URL without reloading
    ["error", "error_code", "error_description"].forEach((k) => {
      url.searchParams.delete(k);
      hashParams.delete(k);
    });
    const nextHash = hashParams.toString();
    const cleaned = `${url.pathname}${url.search}${nextHash ? `#${nextHash}` : ""}`;
    window.history.replaceState({}, document.title, cleaned);

    return mapAuthErrorMessage(decodeURIComponent(rawError.replace(/\+/g, " ")));
  } catch {
    return null;
  }
}

export async function resetSupabasePassword(email: string): Promise<{ error: string | null }> {
  const cleaned = email.trim();
  if (!isValidEmail(cleaned)) {
    return { error: "Please enter a valid email address." };
  }
  const client = getSupabaseClient();
  if (!client) {
    return { error: "Password reset requires Supabase Auth to be configured." };
  }
  const redirectTo =
    typeof window !== "undefined" ? `${window.location.origin}/settings` : undefined;
  const { error } = await client.auth.resetPasswordForEmail(cleaned, {
    redirectTo,
  });
  return { error: error ? mapAuthErrorMessage(error.message) : null };
}

export async function signInWithGoogle(): Promise<{ error: string | null }> {
  const client = getSupabaseClient();
  if (!client) {
    return {
      error:
        "Google sign-in is not configured yet. Please enable Google OAuth in Supabase Dashboard or continue with Email.",
    };
  }
  const redirectTo =
    typeof window !== "undefined" ? `${window.location.origin}/` : undefined;
  const { error } = await client.auth.signInWithOAuth({
    provider: "google",
    options: {
      redirectTo,
      queryParams: {
        prompt: "select_account",
      },
    },
  });
  return { error: error ? mapAuthErrorMessage(error.message) : null };
}

export function getLocalAccountToken(): string | null {
  if (typeof window === "undefined") return null;
  const token = window.localStorage.getItem(LOCAL_ACCOUNT_TOKEN_KEY);
  return token && token.trim().length > 10 ? token.trim() : null;
}

export function setLocalAccountToken(token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(LOCAL_ACCOUNT_TOKEN_KEY, token.trim());
}

export function clearLocalAccountToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(LOCAL_ACCOUNT_TOKEN_KEY);
}

/**
 * Upload an image screenshot to Supabase Storage `journal-screenshots` bucket.
 * In Local Sandbox Mode, gracefully returns an error guiding metadata-only attachment.
 */
export async function uploadJournalScreenshot(
  file: File,
  entryId: string
): Promise<{ path: string | null; error: string | null }> {
  const client = getSupabaseClient();
  if (!client) {
    return {
      path: null,
      error:
        "Supabase Storage is unavailable in Local Sandbox Mode. Add a screenshot reference path manually below.",
    };
  }
  const { data: userData } = await client.auth.getUser();
  const userId = userData.user?.id;
  if (!userId) {
    return {
      path: null,
      error: "Please sign in via Settings to upload screenshots to Supabase Storage.",
    };
  }
  const safeName = file.name.replace(/[^a-zA-Z0-9._-]/g, "_");
  const objectKey = `${userId}/${entryId}/${Date.now()}_${safeName}`;
  const { error } = await client.storage
    .from("journal-screenshots")
    .upload(objectKey, file, { upsert: true });

  if (error) {
    return { path: null, error: error.message };
  }
  return { path: objectKey, error: null };
}
