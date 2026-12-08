"use client";

import React from "react";
import Link from "next/link";
import { AlertTriangle, RefreshCw, ServerCrash, WifiOff } from "lucide-react";
import { ApiError, getApiBaseUrl } from "@/lib/api";

export function ErrorBanner({
  error,
  onRetry,
  className = "",
}: {
  error: unknown;
  onRetry?: () => void;
  className?: string;
}) {
  if (!error) return null;

  const isApi = error instanceof ApiError;
  const isMarketUnavailable = isApi && error.code === "MARKET_DATA_UNAVAILABLE";
  const isColdStart = isApi && error.code === "QUANT_ENGINE_COLD_START";
  const isNetwork = isApi && error.code === "NETWORK_ERROR";
  const message =
    error instanceof Error
      ? error.message
      : typeof error === "string"
        ? error
        : "An unexpected error occurred.";
  const isFunctionInvocationFailure = /FUNCTION_INVOCATION_FAILED/i.test(message);

  const configuredApiUrl = getApiBaseUrl();
  const isLocalhostTarget =
    configuredApiUrl.includes("127.0.0.1") || configuredApiUrl.includes("localhost");
  const isCloudLocalhostMismatch =
    isNetwork &&
    isLocalhostTarget &&
    typeof window !== "undefined" &&
    !["127.0.0.1", "localhost"].includes(window.location.hostname);

  const title = isFunctionInvocationFailure
    ? "Hosted Quant Function Failed"
    : isMarketUnavailable
    ? "Market Data Unavailable (Zero Fabricated Prices)"
    : isColdStart
      ? "Quant Engine Waking Up"
      : isNetwork
        ? "Cannot Connect to Quant Engine"
        : "Action Failed";

  return (
    <div
      role="alert"
      className={`rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs ${className}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2.5">
          {isMarketUnavailable ? (
            <WifiOff className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          ) : isNetwork ? (
            <ServerCrash className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          ) : (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          )}
          <div>
            <div className="font-semibold text-ink-primary">{title}</div>
            <p className="mt-0.5 text-ink-secondary">{message}</p>
            {isFunctionInvocationFailure && (
              <p className="mt-1 text-[11px] text-amber-300/90">
                The host failed before the API returned a response. Check this
                deployment&apos;s function logs and verify the backend service
                routing plus <span className="font-mono">DATABASE_URL</span> and
                either <span className="font-mono">APP_AUTH_SECRET</span> or{" "}
                <span className="font-mono">SUPABASE_JWT_SECRET</span>.
              </p>
            )}
            {isCloudLocalhostMismatch && (
              <p className="mt-1 text-[11px] text-amber-300/90">
                Hosted deployment detected: configure{" "}
                <span className="font-mono">NEXT_PUBLIC_QUANT_API_URL</span> in Vercel
                Project Settings to point to your live FastAPI Quant Service URL (e.g.
                Render/Railway) and enable its CORS origin.
              </p>
            )}
            {isMarketUnavailable && (
              <p className="mt-1 text-[11px] text-ink-muted">
                All configured providers failed or rate-limited and no cached bar exists. Vijay TradeLab strictly refuses to generate fake prices.{" "}
                <Link href="/settings" className="text-brand underline">
                  Inspect Feed Health
                </Link>
              </p>
            )}
          </div>
        </div>

        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1 rounded border border-subtle bg-elevated px-2.5 py-1 text-[11px] font-medium text-ink-primary hover:border-brand/50"
          >
            <RefreshCw className="h-3 w-3" />
            Retry
          </button>
        )}
      </div>
    </div>
  );
}
