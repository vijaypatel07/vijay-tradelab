"use client";

import React, { useEffect, useState } from "react";
import { Eye, EyeOff, LogOut, X } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import {
  getSupabaseClient,
  isValidEmail,
  mapAuthErrorMessage,
  resetSupabasePassword,
  signInWithGoogle,
} from "@/lib/supabase";

type AuthView = "SIGNIN" | "SIGNUP" | "RESET";

const REMEMBER_EMAIL_KEY = "vtl_remember_email";

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-[18px] w-[18px] shrink-0" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.5 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.57-5.17 3.57-8.82z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96H1.29v3.09C3.26 21.3 7.31 24 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.27 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.98-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
      />
    </svg>
  );
}

export function AuthModal({
  open,
  initialMode = "SIGNIN",
  onClose,
}: {
  open: boolean;
  initialMode?: "SIGNIN" | "SIGNUP";
  onClose: () => void;
}) {
  const {
    authMode,
    isSignedIn,
    profile,
    userEmail,
    authModalError,
    clearAuthModalError,
    registerLocalAccount,
    loginLocalAccount,
    signOut,
  } = useWorkspace();

  const [view, setView] = useState<AuthView>(initialMode);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setView(initialMode);
    setErr(authModalError ?? null);
    setMsg(null);
    setPassword("");
    setShowPassword(false);

    try {
      const saved = window.localStorage.getItem(REMEMBER_EMAIL_KEY);
      if (saved) {
        setEmail(saved);
        setRememberMe(true);
      }
    } catch {
      /* ignore storage restrictions */
    }
  }, [open, initialMode, authModalError]);

  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !busy) onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, busy, onClose]);

  if (!open) return null;

  function switchView(next: AuthView) {
    setView(next);
    setErr(null);
    setMsg(null);
    clearAuthModalError();
  }

  function persistRememberedEmail(cleanedEmail: string) {
    try {
      if (rememberMe && cleanedEmail) {
        window.localStorage.setItem(REMEMBER_EMAIL_KEY, cleanedEmail);
      } else {
        window.localStorage.removeItem(REMEMBER_EMAIL_KEY);
      }
    } catch {
      /* ignore storage restrictions */
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setErr(null);
    setMsg(null);
    clearAuthModalError();

    const cleanedEmail = email.trim().toLowerCase();
    if (!isValidEmail(cleanedEmail)) {
      setErr("Please enter a valid email address.");
      return;
    }

    if (view === "RESET") {
      setBusy(true);
      const { error } = await resetSupabasePassword(cleanedEmail);
      setBusy(false);
      if (error) {
        setErr(error);
      } else {
        setMsg("Password reset link sent. Please check your email inbox.");
      }
      return;
    }

    if (password.length < 6) {
      setErr("Password must be at least 6 characters long.");
      return;
    }

    setBusy(true);
    try {
      if (authMode === "SUPABASE") {
        const sb = getSupabaseClient();
        if (!sb) {
          setErr("Authentication service is not configured.");
          return;
        }

        if (view === "SIGNIN") {
          const { error } = await sb.auth.signInWithPassword({
            email: cleanedEmail,
            password,
          });
          if (error) {
            setErr(mapAuthErrorMessage(error.message));
            return;
          }
          persistRememberedEmail(cleanedEmail);
          setPassword("");
          onClose();
        } else {
          const displayName = name.trim() || cleanedEmail.split("@")[0];
          const { data, error } = await sb.auth.signUp({
            email: cleanedEmail,
            password,
            options: {
              data: { display_name: displayName },
              emailRedirectTo:
                typeof window !== "undefined" ? `${window.location.origin}/` : undefined,
            },
          });
          if (error) {
            setErr(mapAuthErrorMessage(error.message));
            return;
          }
          persistRememberedEmail(cleanedEmail);
          setPassword("");
          if (data.session) {
            onClose();
          } else {
            setMsg(
              "Account created! Check your email inbox to confirm your address, then sign in."
            );
            setView("SIGNIN");
          }
        }
      } else {
        // Local dev fallback when Supabase env vars are not configured
        if (view === "SIGNIN") {
          await loginLocalAccount({
            identifier: cleanedEmail,
            password,
          });
          persistRememberedEmail(cleanedEmail);
          setPassword("");
          onClose();
        } else {
          const baseUser = cleanedEmail
            .split("@")[0]
            .replace(/[^a-zA-Z0-9_.-]/g, "_")
            .slice(0, 28);
          const safeUsername = baseUser.length >= 3 ? baseUser : `user_${baseUser}`;
          await registerLocalAccount({
            username: safeUsername,
            display_name: name.trim() || safeUsername,
            email: cleanedEmail,
            password,
            initial_capital: 500000,
            preferred_market: "NSE",
            charge_profile: "NSE_CNC",
          });
          persistRememberedEmail(cleanedEmail);
          setPassword("");
          onClose();
        }
      }
    } catch (error) {
      setErr(
        mapAuthErrorMessage(
          error instanceof Error ? error.message : "Something went wrong. Please try again."
        )
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleGoogleSignIn() {
    setBusy(true);
    setErr(null);
    setMsg(null);
    clearAuthModalError();
    const { error } = await signInWithGoogle();
    if (error) {
      setErr(error);
      setBusy(false);
    }
  }

  async function handleSignOut() {
    setBusy(true);
    try {
      await signOut();
      onClose();
    } finally {
      setBusy(false);
    }
  }

  const title =
    view === "SIGNIN"
      ? "Sign in"
      : view === "SIGNUP"
        ? "Create an account"
        : "Reset password";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-title"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <div className="relative w-full max-w-[400px] rounded-xl border border-subtle bg-surface p-7 shadow-2xl">
        <button
          type="button"
          onClick={onClose}
          disabled={busy}
          aria-label="Close sign in dialog"
          className="absolute right-4 top-4 rounded-md p-1.5 text-ink-muted transition hover:bg-elevated hover:text-ink-primary disabled:opacity-50"
        >
          <X className="h-4 w-4" />
        </button>

        {/* Signed-in state */}
        {isSignedIn && profile ? (
          <div className="space-y-5">
            <div>
              <h2
                id="auth-modal-title"
                className="text-2xl font-bold tracking-tight text-ink-primary"
              >
                Account
              </h2>
              <p className="mt-1 text-sm text-ink-secondary">
                You are currently signed in.
              </p>
            </div>

            <div className="rounded-lg border border-subtle bg-elevated/60 p-4">
              <div className="text-sm font-semibold text-ink-primary">
                {profile.display_name}
              </div>
              <div className="mt-0.5 text-xs text-ink-muted">
                {userEmail || profile.email || profile.username || "Active trader"}
              </div>
            </div>

            <div className="flex flex-col gap-2.5">
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSignOut()}
                className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-md border border-subtle bg-canvas text-sm font-medium text-ink-primary transition hover:border-rose-500/50 hover:text-bear disabled:opacity-50"
              >
                <LogOut className="h-4 w-4" />
                {busy ? "Signing out..." : "Sign out"}
              </button>
              <button
                type="button"
                onClick={onClose}
                className="h-10 w-full rounded-md text-sm font-medium text-ink-secondary transition hover:text-ink-primary"
              >
                Close
              </button>
            </div>
          </div>
        ) : (
          <div>
            {/* Heading + mode toggle link */}
            <div className="mb-6">
              <h2
                id="auth-modal-title"
                className="text-[28px] font-bold leading-tight tracking-tight text-ink-primary"
              >
                {title}
              </h2>
              <p className="mt-1.5 text-sm text-ink-secondary">
                {view === "SIGNIN" ? (
                  <>
                    or{" "}
                    <button
                      type="button"
                      onClick={() => switchView("SIGNUP")}
                      className="font-medium text-[#0061ff] hover:underline dark:text-[#4d90ff]"
                    >
                      create an account
                    </button>
                  </>
                ) : view === "SIGNUP" ? (
                  <>
                    or{" "}
                    <button
                      type="button"
                      onClick={() => switchView("SIGNIN")}
                      className="font-medium text-[#0061ff] hover:underline dark:text-[#4d90ff]"
                    >
                      sign in
                    </button>
                  </>
                ) : (
                  <>
                    Enter your email to receive a reset link, or{" "}
                    <button
                      type="button"
                      onClick={() => switchView("SIGNIN")}
                      className="font-medium text-[#0061ff] hover:underline dark:text-[#4d90ff]"
                    >
                      back to sign in
                    </button>
                  </>
                )}
              </p>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              {view === "SIGNUP" && (
                <div>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Full name (optional)"
                    autoComplete="name"
                    className="h-11 w-full rounded-sm border border-subtle bg-canvas px-3.5 text-sm text-ink-primary placeholder:text-ink-muted focus:border-[#0061ff] focus:outline-none focus:ring-1 focus:ring-[#0061ff]"
                  />
                </div>
              )}

              <div>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Email"
                  autoComplete="email"
                  required
                  className="h-11 w-full rounded-sm border border-subtle bg-canvas px-3.5 text-sm text-ink-primary placeholder:text-ink-muted focus:border-[#0061ff] focus:outline-none focus:ring-1 focus:ring-[#0061ff]"
                />
              </div>

              {view !== "RESET" && (
                <div className="relative">
                  <input
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password"
                    autoComplete={view === "SIGNIN" ? "current-password" : "new-password"}
                    required
                    minLength={6}
                    className="h-11 w-full rounded-sm border border-subtle bg-canvas pl-3.5 pr-10 text-sm text-ink-primary placeholder:text-ink-muted focus:border-[#0061ff] focus:outline-none focus:ring-1 focus:ring-[#0061ff]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-ink-muted hover:text-ink-primary"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              )}

              {view === "SIGNIN" && (
                <label className="flex w-fit cursor-pointer select-none items-center gap-2.5 text-sm text-ink-secondary">
                  <input
                    type="checkbox"
                    checked={rememberMe}
                    onChange={(e) => setRememberMe(e.target.checked)}
                    className="h-4 w-4 rounded border-subtle accent-[#0061ff]"
                  />
                  Remember me
                </label>
              )}

              {err && (
                <div
                  role="alert"
                  className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs leading-relaxed text-bear"
                >
                  {err}
                </div>
              )}

              {msg && (
                <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs leading-relaxed text-bull">
                  {msg}
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="h-11 w-full rounded-sm bg-[#0061ff] text-sm font-semibold text-white transition hover:bg-[#0052d6] disabled:cursor-not-allowed disabled:opacity-60"
              >
                {busy
                  ? "Please wait..."
                  : view === "SIGNIN"
                    ? "Sign in"
                    : view === "SIGNUP"
                      ? "Create account"
                      : "Send reset link"}
              </button>
            </form>

            {view !== "RESET" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleGoogleSignIn()}
                className="mt-3 flex h-11 w-full items-center justify-center gap-2.5 rounded-sm border border-subtle bg-white text-sm font-medium text-neutral-800 transition hover:bg-neutral-50 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-elevated dark:text-ink-primary dark:hover:bg-canvas"
              >
                <GoogleIcon />
                {view === "SIGNIN" ? "Sign in with Google" : "Sign up with Google"}
              </button>
            )}

            {view === "SIGNIN" && (
              <div className="mt-4">
                <button
                  type="button"
                  onClick={() => switchView("RESET")}
                  className="text-sm font-medium text-[#0061ff] hover:underline dark:text-[#4d90ff]"
                >
                  Forgotten your password?
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
