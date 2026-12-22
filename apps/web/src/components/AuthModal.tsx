"use client";

import React, { useEffect, useState } from "react";
import { KeyRound, LogIn, LogOut, Mail, ShieldCheck, UserPlus, Users, X } from "lucide-react";
import { useWorkspace } from "@/context/WorkspaceContext";
import { cn } from "@/lib/cn";
import { formatDateTimeIST } from "@/lib/format";
import {
  getSupabaseClient,
  resetSupabasePassword,
  sendSupabaseEmailOtp,
  signInWithOAuthProvider,
  verifySupabaseEmailOtp,
} from "@/lib/supabase";
import type { ChargeProfile, PreferredMarket } from "@/types/api";

export function AuthModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const {
    authMode,
    accountSessionKind,
    profile,
    localAccounts,
    refreshProfile,
    refreshPortfolios,
    registerLocalAccount,
    loginLocalAccount,
    signOut,
  } = useWorkspace();

  const [mode, setMode] = useState<"SIGNIN" | "REGISTER" | "OTP">("SIGNIN");
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [otpToken, setOtpToken] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [initialCapital, setInitialCapital] = useState("500000");
  const [preferredMarket, setPreferredMarket] = useState<PreferredMarket>("NSE");
  const [chargeProfile, setChargeProfile] = useState<ChargeProfile>("NSE_CNC");

  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [open, onClose]);

  if (!open) return null;

  async function handleLocalRegister(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      await registerLocalAccount({
        username: username.trim(),
        display_name: displayName.trim() || username.trim(),
        email: email.trim() || null,
        password,
        initial_capital: Number(initialCapital) || 500000,
        preferred_market: preferredMarket,
        charge_profile: chargeProfile,
      });
      setUsername("");
      setDisplayName("");
      setEmail("");
      setPassword("");
      onClose();
    } catch (error) {
      setErr(
        error instanceof Error && error.message
          ? error.message
          : "Could not create account. Please verify backend and database connectivity."
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleLocalLogin(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      await loginLocalAccount({
        identifier: identifier.trim(),
        password,
      });
      setPassword("");
      onClose();
    } catch (error) {
      setErr(
        error instanceof Error && error.message
          ? error.message
          : "Login failed. Please verify your credentials and backend connection."
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleSupabaseSubmit(e: React.FormEvent) {
    e.preventDefault();
    const sb = getSupabaseClient();
    if (!sb) return;
    setBusy(true);
    setErr(null);
    setMsg(null);
    try {
      if (mode === "SIGNIN") {
        const { error } = await sb.auth.signInWithPassword({ email, password });
        if (error) throw error;
        await Promise.all([
          refreshProfile(),
          refreshPortfolios(),
        ]);
        setPassword("");
        onClose();
      } else {
        const { error } = await sb.auth.signUp({
          email,
          password,
          options: {
            data: { display_name: displayName.trim() || email.split("@")[0] },
          },
        });
        if (error) throw error;
        const { data } = await sb.auth.getSession();
        if (data.session) {
          await Promise.all([
            refreshProfile(),
            refreshPortfolios(),
          ]);
          setPassword("");
          setMsg("Account created and signed in.");
          onClose();
        } else {
          setPassword("");
          setMsg("Account created. Check your inbox to confirm email or sign in.");
        }
      }
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Supabase auth error.");
    } finally {
      setBusy(false);
    }
  }

  async function handleOAuth(provider: "google" | "azure") {
    setBusy(true);
    setErr(null);
    setMsg(null);
    const { error } = await signInWithOAuthProvider(provider);
    if (error) {
      setErr(error);
      setBusy(false);
    }
  }

  async function handleSendOtp(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    const { error } = await sendSupabaseEmailOtp(email);
    setBusy(false);
    if (error) {
      setErr(error);
    } else {
      setOtpSent(true);
      setMsg("6-digit verification code sent to your email inbox.");
    }
  }

  async function handleVerifyOtp(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setMsg(null);
    const { error } = await verifySupabaseEmailOtp(email, otpToken);
    if (error) {
      setErr(error);
      setBusy(false);
      return;
    }
    await Promise.all([refreshProfile(), refreshPortfolios()]);
    setOtpToken("");
    setOtpSent(false);
    setBusy(false);
    onClose();
  }

  async function handlePasswordReset() {
    if (!email.trim()) {
      setErr("Enter your email address first to receive a password reset link.");
      return;
    }
    setBusy(true);
    setErr(null);
    setMsg(null);
    const { error } = await resetSupabasePassword(email);
    setBusy(false);
    if (error) setErr(error);
    else setMsg("Password reset link sent to your email address.");
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="auth-modal-title"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <div className="panel w-full max-w-lg p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between border-b border-subtle pb-3">
          <div>
            <h2
              id="auth-modal-title"
              className="flex items-center gap-2 text-sm font-bold text-ink-primary"
            >
              <Users className="h-4 w-4 text-brand" />
              Trader Accounts & Dedicated Workspaces
            </h2>
            <p className="text-[11px] text-ink-muted">
              Each account isolates its own virtual funds, orders, journals & saved tab
              layout
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close account dialog"
            className="rounded p-1 text-ink-muted hover:bg-elevated hover:text-ink-primary"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Active session status banner */}
        {profile && (
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-subtle bg-elevated/60 px-3 py-2 text-xs">
            <div>
              <div className="font-semibold text-ink-primary">
                Active: {profile.display_name}
                {profile.username ? (
                  <span className="ml-1.5 font-mono text-[11px] text-brand">
                    @{profile.username}
                  </span>
                ) : null}
              </div>
              <div className="text-[10px] text-ink-muted">
                Session: {accountSessionKind}
                {profile.email ? ` · ${profile.email}` : ""}
              </div>
            </div>
            {accountSessionKind !== "LOCAL_SANDBOX" && (
              <button
                type="button"
                onClick={() => void signOut()}
                className="inline-flex items-center gap-1 rounded border border-subtle bg-canvas px-2.5 py-1 text-[11px] text-ink-secondary hover:border-rose-500/50 hover:text-bear"
              >
                <LogOut className="h-3 w-3" />
                Sign Out
              </button>
            )}
          </div>
        )}

        {/* OAuth Single Sign-On (Google & Microsoft via Supabase Auth) */}
        <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleOAuth("google")}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-subtle bg-elevated px-3 py-2 text-xs font-semibold text-ink-primary transition hover:border-brand/50 hover:bg-surface disabled:opacity-50"
          >
            <svg viewBox="0 0 24 24" className="h-4 w-4 shrink-0" aria-hidden="true">
              <path fill="#4285F4" d="M23.5 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.57-5.17 3.57-8.82z" />
              <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96H1.29v3.09C3.26 21.3 7.31 24 12 24z" />
              <path fill="#FBBC05" d="M5.27 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.98-3.09z" />
              <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z" />
            </svg>
            Continue with Google
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleOAuth("azure")}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-subtle bg-elevated px-3 py-2 text-xs font-semibold text-ink-primary transition hover:border-brand/50 hover:bg-surface disabled:opacity-50"
          >
            <svg viewBox="0 0 24 24" className="h-4 w-4 shrink-0" aria-hidden="true">
              <rect x="1" y="1" width="10" height="10" fill="#F25022" />
              <rect x="13" y="1" width="10" height="10" fill="#7FBA00" />
              <rect x="1" y="13" width="10" height="10" fill="#00A4EF" />
              <rect x="13" y="13" width="10" height="10" fill="#FFB900" />
            </svg>
            Continue with Microsoft
          </button>
        </div>

        {/* Mode Tabs */}
        <div className="mb-4 grid grid-cols-3 gap-1.5 rounded-lg border border-subtle bg-elevated p-1 text-xs">
          <button
            type="button"
            onClick={() => {
              setMode("REGISTER");
              setErr(null);
              setMsg(null);
            }}
            className={cn(
              "inline-flex items-center justify-center gap-1 rounded-md py-1.5 font-semibold transition",
              mode === "REGISTER"
                ? "bg-brand text-white"
                : "text-ink-secondary hover:text-ink-primary"
            )}
          >
            <UserPlus className="h-3.5 w-3.5" />
            Register
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("SIGNIN");
              setErr(null);
              setMsg(null);
            }}
            className={cn(
              "inline-flex items-center justify-center gap-1 rounded-md py-1.5 font-semibold transition",
              mode === "SIGNIN"
                ? "bg-brand text-white"
                : "text-ink-secondary hover:text-ink-primary"
            )}
          >
            <LogIn className="h-3.5 w-3.5" />
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("OTP");
              setErr(null);
              setMsg(null);
            }}
            className={cn(
              "inline-flex items-center justify-center gap-1 rounded-md py-1.5 font-semibold transition",
              mode === "OTP"
                ? "bg-brand text-white"
                : "text-ink-secondary hover:text-ink-primary"
            )}
          >
            <Mail className="h-3.5 w-3.5" />
            Email OTP
          </button>
        </div>

        {mode === "OTP" ? (
          <form onSubmit={otpSent ? handleVerifyOtp : handleSendOtp} className="space-y-3 text-xs">
            <div>
              <label className="mb-1 block text-ink-secondary">Email Address</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                placeholder="trader@example.com"
                className="input-terminal w-full px-3 py-2"
              />
            </div>
            {otpSent && (
              <div>
                <label className="mb-1 block text-ink-secondary">6-Digit OTP Code</label>
                <input
                  type="text"
                  inputMode="numeric"
                  value={otpToken}
                  onChange={(e) => setOtpToken(e.target.value)}
                  required
                  placeholder="123456"
                  className="input-terminal num-mono w-full px-3 py-2 tracking-[0.25em]"
                />
              </div>
            )}
            {err && <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[11px] text-bear">{err}</div>}
            {msg && <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-[11px] text-bull">{msg}</div>}
            <button
              type="submit"
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-brand py-2 font-semibold text-white disabled:opacity-50"
            >
              <KeyRound className="h-3.5 w-3.5" />
              {busy ? "Please wait..." : otpSent ? "Verify OTP & Sign In" : "Send Verification Code"}
            </button>
            {otpSent && (
              <button
                type="button"
                onClick={() => setOtpSent(false)}
                className="w-full text-center text-[11px] text-ink-muted hover:text-brand"
              >
                Use a different email / resend code
              </button>
            )}
          </form>
        ) : authMode === "SUPABASE" ? (
          <form onSubmit={handleSupabaseSubmit} className="space-y-3 text-xs">
            {mode === "REGISTER" && (
              <div>
                <label className="mb-1 block text-ink-secondary">Display Name</label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="Aarav Mehta"
                  className="input-terminal w-full px-3 py-2"
                />
              </div>
            )}
            <div>
              <label className="mb-1 block text-ink-secondary">Email</label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="input-terminal w-full px-3 py-2"
                placeholder="trader@example.com"
              />
            </div>
            <div>
              <label className="mb-1 block text-ink-secondary">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={6}
                className="input-terminal w-full px-3 py-2"
              />
            </div>

            {err && <div className="text-[11px] text-bear">{err}</div>}
            {msg && <div className="text-[11px] text-bull">{msg}</div>}

            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-md bg-brand py-2 font-semibold text-white disabled:opacity-50"
            >
              {busy
                ? "Please wait..."
                : mode === "REGISTER"
                  ? "Create Cloud Account"
                  : "Sign In"}
            </button>

            {mode === "SIGNIN" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handlePasswordReset()}
                className="w-full text-center text-[11px] text-ink-muted hover:text-brand"
              >
                Forgot password? Send reset link
              </button>
            )}
          </form>
        ) : mode === "REGISTER" ? (
          <form onSubmit={handleLocalRegister} className="space-y-3 text-xs">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-ink-secondary">
                  Username <span className="text-bear">*</span>
                </label>
                <input
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="e.g. rahul_trader"
                  pattern="^[a-zA-Z0-9_.-]{3,32}$"
                  title="3-32 letters, numbers, dots, underscores, or hyphens"
                  required
                  className="input-terminal w-full px-3 py-2 font-mono"
                />
              </div>
              <div>
                <label className="mb-1 block text-ink-secondary">
                  Display Name <span className="text-bear">*</span>
                </label>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="e.g. Rahul Sharma"
                  minLength={2}
                  required
                  className="input-terminal w-full px-3 py-2"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-ink-secondary">
                  Email (optional)
                </label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="rahul@example.com"
                  className="input-terminal w-full px-3 py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-ink-secondary">
                  Password (min 6 chars) <span className="text-bear">*</span>
                </label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  minLength={6}
                  required
                  className="input-terminal w-full px-3 py-2"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="min-w-0 leading-tight text-ink-secondary">
                    Starter Capital (₹)
                  </label>
                </div>
                <input
                  type="number"
                  min={1000}
                  step={1000}
                  value={initialCapital}
                  onChange={(e) => setInitialCapital(e.target.value)}
                  className="input-terminal num-mono w-full px-2.5 py-2"
                />
              </div>
              <div>
                <label className="mb-1 flex min-h-[18px] items-center leading-tight text-ink-secondary">
                  Market
                </label>
                <select
                  value={preferredMarket}
                  onChange={(e) =>
                    setPreferredMarket(e.target.value as PreferredMarket)
                  }
                  className="input-terminal w-full px-2.5 py-2"
                >
                  <option value="NSE">NSE</option>
                  <option value="BSE">BSE</option>
                  <option value="BOTH">NSE + BSE</option>
                </select>
              </div>
              <div>
                <div className="mb-1 flex items-center gap-1">
                  <label className="min-w-0 leading-tight text-ink-secondary">
                    Default Segment
                  </label>
                </div>
                <select
                  value={chargeProfile}
                  onChange={(e) =>
                    setChargeProfile(e.target.value as ChargeProfile)
                  }
                  className="input-terminal w-full px-2.5 py-2"
                >
                  <option value="NSE_CNC">Cash Delivery (CNC)</option>
                  <option value="NSE_MIS">Intraday (MIS)</option>
                  <option value="RAW">Raw Zero-Fee</option>
                </select>
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              <div className="flex flex-1 items-center gap-2 rounded border border-subtle bg-elevated/50 p-2 text-[11px] text-ink-muted">
                <ShieldCheck className="h-4 w-4 shrink-0 text-bull" />
                <span>
                  Automatically provisions an isolated virtual paper portfolio, PBKDF2
                  password lock, and personal saved tab layout.
                </span>
              </div>
            </div>

            {err && (
              <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[11px] leading-relaxed text-bear">
                {err}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-md bg-brand py-2 font-semibold text-white hover:opacity-90 disabled:opacity-50"
            >
              {busy ? "Creating Account..." : "Create Account & Enter Terminal"}
            </button>
          </form>
        ) : (
          <div className="space-y-3 text-xs">
            {localAccounts.length > 0 && (
              <div>
                <div className="mb-1.5 text-[11px] font-medium text-ink-secondary">
                  Quick Select Existing Account (requires password):
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {localAccounts.map((acc) => (
                    <button
                      key={acc.user_id}
                      type="button"
                      onClick={() => {
                        setIdentifier(acc.username);
                        setErr(null);
                      }}
                      title={`Created ${formatDateTimeIST(acc.created_at, { dateOnly: true })}`}
                      className={cn(
                        "rounded-md border px-2.5 py-1 text-[11px] transition",
                        identifier === acc.username
                          ? "border-brand bg-brand/15 text-brand font-semibold"
                          : "border-subtle bg-elevated text-ink-secondary hover:border-brand/40 hover:text-ink-primary"
                      )}
                    >
                      {acc.display_name}{" "}
                      <span className="font-mono text-[10px] opacity-75">
                        @{acc.username}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}

            <form onSubmit={handleLocalLogin} className="space-y-3">
              <div>
                <label className="mb-1 block text-ink-secondary">
                  Username or Email
                </label>
                <input
                  type="text"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="rahul_trader"
                  required
                  className="input-terminal w-full px-3 py-2"
                />
              </div>
              <div>
                <label className="mb-1 block text-ink-secondary">Password</label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  className="input-terminal w-full px-3 py-2"
                />
              </div>

              {err && (
                <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[11px] leading-relaxed text-bear">
                  {err}
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="w-full rounded-md bg-brand py-2 font-semibold text-white hover:opacity-90 disabled:opacity-50"
              >
                {busy ? "Signing In..." : "Sign In to Account"}
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}
