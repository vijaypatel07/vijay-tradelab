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

export async function resetSupabasePassword(email: string): Promise<{ error: string | null }> {
  const client = getSupabaseClient();
  if (!client) {
    return { error: "Supabase Auth is not configured in this environment." };
  }
  const redirectTo =
    typeof window !== "undefined" ? `${window.location.origin}/settings` : undefined;
  const { error } = await client.auth.resetPasswordForEmail(email.trim(), {
    redirectTo,
  });
  return { error: error ? error.message : null };
}

export async function signInWithOAuthProvider(
  provider: "google" | "azure"
): Promise<{ error: string | null }> {
  const client = getSupabaseClient();
  if (!client) {
    return {
      error: `Configure Supabase Auth (and enable ${
        provider === "google" ? "Google" : "Microsoft / Azure"
      } OAuth in the Supabase Dashboard) to use single sign-on.`,
    };
  }
  const redirectTo =
    typeof window !== "undefined" ? `${window.location.origin}/` : undefined;
  const { error } = await client.auth.signInWithOAuth({
    provider,
    options: {
      redirectTo,
      ...(provider === "azure" ? { scopes: "email profile openid" } : {}),
    },
  });
  return { error: error ? error.message : null };
}

export async function sendSupabaseEmailOtp(
  email: string
): Promise<{ error: string | null }> {
  const client = getSupabaseClient();
  if (!client) {
    return {
      error: "Email OTP requires Supabase Auth to be configured.",
    };
  }
  const { error } = await client.auth.signInWithOtp({
    email: email.trim(),
    options: {
      shouldCreateUser: true,
    },
  });
  return { error: error ? error.message : null };
}

export async function verifySupabaseEmailOtp(
  email: string,
  token: string
): Promise<{ error: string | null }> {
  const client = getSupabaseClient();
  if (!client) {
    return { error: "Email OTP requires Supabase Auth to be configured." };
  }
  const { error } = await client.auth.verifyOtp({
    email: email.trim(),
    token: token.trim(),
    type: "email",
  });
  return { error: error ? error.message : null };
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
