"use client";

import React, { useId } from "react";

interface BrandLogoProps {
  size?: number;
  className?: string;
}

export function BrandLogo({ size = 32, className = "" }: BrandLogoProps) {
  const uid = useId().replace(/:/g, "");
  const bgId = `vtl-mark-bg-${uid}`;
  const accentId = `vtl-mark-accent-${uid}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <defs>
        <linearGradient id={bgId} x1="6" y1="4" x2="58" y2="60" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0f172a" />
          <stop offset="100%" stopColor="#09111f" />
        </linearGradient>
        <linearGradient id={accentId} x1="12" y1="48" x2="52" y2="14" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#10b981" />
          <stop offset="100%" stopColor="#38bdf8" />
        </linearGradient>
      </defs>
      <rect
        x="3"
        y="3"
        width="58"
        height="58"
        rx="14"
        fill={`url(#${bgId})`}
        stroke="#38bdf8"
        strokeOpacity="0.4"
        strokeWidth="2"
      />
      <rect x="14" y="34" width="6" height="14" rx="2" fill="#ef4444" fillOpacity="0.9" />
      <line x1="17" y1="29" x2="17" y2="51" stroke="#ef4444" strokeWidth="2" strokeLinecap="round" />
      <rect x="26" y="25" width="6" height="17" rx="2" fill="#10b981" />
      <line x1="29" y1="20" x2="29" y2="46" stroke="#10b981" strokeWidth="2" strokeLinecap="round" />
      <rect x="38" y="16" width="6" height="18" rx="2" fill="#38bdf8" />
      <line x1="41" y1="11" x2="41" y2="39" stroke="#38bdf8" strokeWidth="2" strokeLinecap="round" />
      <path
        d="M13 44 L29 30 L40 24 L52 13"
        stroke={`url(#${accentId})`}
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M45 13 H52 V20"
        stroke="#10b981"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
