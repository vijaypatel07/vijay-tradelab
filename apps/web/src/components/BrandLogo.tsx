"use client";

import React, { useId } from "react";

interface BrandLogoProps {
  size?: number;
  className?: string;
}

export function BrandLogo({ size = 32, className = "" }: BrandLogoProps) {
  const uid = useId().replace(/:/g, "");
  const bgId = `vtl-mark-bg-${uid}`;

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
          <stop offset="0%" stopColor="#10b981" />
          <stop offset="100%" stopColor="#059669" />
        </linearGradient>
      </defs>
      <rect
        x="3"
        y="3"
        width="58"
        height="58"
        rx="16"
        fill={`url(#${bgId})`}
      />
      <rect x="15" y="34" width="6" height="14" rx="2" fill="#ffffff" fillOpacity="0.65" />
      <line x1="18" y1="29" x2="18" y2="51" stroke="#ffffff" strokeOpacity="0.65" strokeWidth="2" strokeLinecap="round" />
      <rect x="27" y="25" width="6" height="17" rx="2" fill="#ffffff" fillOpacity="0.88" />
      <line x1="30" y1="20" x2="30" y2="46" stroke="#ffffff" strokeOpacity="0.88" strokeWidth="2" strokeLinecap="round" />
      <rect x="39" y="16" width="6" height="18" rx="2" fill="#ffffff" />
      <line x1="42" y1="11" x2="42" y2="39" stroke="#ffffff" strokeWidth="2" strokeLinecap="round" />
      <path
        d="M14 45 L30 31 L41 24 L52 14"
        stroke="#ecfdf5"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M45 14 H52 V21"
        stroke="#ecfdf5"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
