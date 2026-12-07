import React from "react";

export function SkeletonBlock({
  className = "h-4 w-full",
}: {
  className?: string;
}) {
  return (
    <div
      className={`animate-pulse rounded-md bg-elevated/80 border border-subtle/40 ${className}`}
      aria-hidden="true"
    />
  );
}

export function CardGridSkeleton({ cards = 4 }: { cards?: number }) {
  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
      {Array.from({ length: cards }).map((_, idx) => (
        <div key={idx} className="panel p-4 space-y-2.5">
          <SkeletonBlock className="h-3 w-24" />
          <SkeletonBlock className="h-6 w-32" />
          <SkeletonBlock className="h-3 w-20" />
        </div>
      ))}
    </div>
  );
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="panel p-4 space-y-2.5">
      <SkeletonBlock className="h-4 w-44" />
      {Array.from({ length: rows }).map((_, idx) => (
        <SkeletonBlock key={idx} className="h-9 w-full" />
      ))}
    </div>
  );
}
