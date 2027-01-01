"use client";

import React, { useState } from "react";
import { Check, Copy } from "lucide-react";
import { cn } from "@/lib/cn";

interface CopyTickerButtonProps {
  symbol: string;
  className?: string;
}

export function CopyTickerButton({ symbol, className }: CopyTickerButtonProps) {
  const [copied, setCopied] = useState(false);

  async function handleCopy(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    try {
      await navigator.clipboard.writeText(symbol);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch {
      /* fallback for restricted clipboard contexts */
      try {
        const ta = document.createElement("textarea");
        ta.value = symbol;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1200);
      } catch {
        /* ignore */
      }
    }
  }

  return (
    <button
      type="button"
      onClick={(e) => void handleCopy(e)}
      title={copied ? `Copied ${symbol}` : `Copy ${symbol}`}
      aria-label={copied ? `Copied ${symbol}` : `Copy ticker ${symbol}`}
      className={cn(
        "inline-flex h-5 w-5 shrink-0 items-center justify-center rounded text-ink-muted transition hover:bg-elevated hover:text-ink-primary",
        copied && "text-bull hover:text-bull",
        className
      )}
    >
      {copied ? (
        <Check className="h-3 w-3" aria-hidden="true" />
      ) : (
        <Copy className="h-3 w-3" aria-hidden="true" />
      )}
    </button>
  );
}
