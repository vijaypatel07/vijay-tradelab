"use client";

import React from "react";
import { HelpTipTrigger } from "@/components/HelpTip";
import { useWorkspace } from "@/context/WorkspaceContext";
import {
  EXPLAIN_LIBRARY,
  type ExplainTopicKey,
  type HelpEntry,
} from "@/lib/helpContent";

export type { ExplainTopicKey };

/**
 * Metric/concept explain badge used in Beginner Explain Mode. Always-on
 * contextual help uses <HelpTip /> instead; both share the same accessible
 * popover implementation.
 */
export function ExplainBadge({
  topic,
  customTitle,
  customText,
  forceShow = false,
  className,
}: {
  topic: ExplainTopicKey;
  customTitle?: string;
  customText?: string;
  forceShow?: boolean;
  className?: string;
}) {
  const { explainMode } = useWorkspace();

  if (!explainMode && !forceShow) return null;

  const entry: HelpEntry = EXPLAIN_LIBRARY[topic];
  const title = customTitle ?? entry.title;
  const summary = customText ?? entry.summary;

  return (
    <HelpTipTrigger
      title={title}
      body={summary}
      formula={entry.formula}
      ariaLabel={`Explain ${title}`}
      className={className}
    />
  );
}
