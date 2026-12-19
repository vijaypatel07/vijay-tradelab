import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { HelpTip, HelpTipTrigger } from "@/components/HelpTip";

describe("HelpTip", () => {
  it("renders an accessible (?) trigger button without an open popover on initial render", () => {
    const html = renderToStaticMarkup(<HelpTip topic="rsi" />);
    expect(html).toContain('type="button"');
    expect(html).toContain('aria-label="More information: RSI (14)"');
    expect(html).toContain('aria-haspopup="dialog"');
    expect(html).toContain('aria-expanded="false"');
    expect(html).toContain("data-help-tip=\"trigger\"");
    expect(html).not.toContain("data-help-tip=\"popover\"");
  });

  it("supports custom aria labels and formula content via the low-level trigger", () => {
    const html = renderToStaticMarkup(
      <HelpTipTrigger
        title="Test help"
        body="A short explanation."
        formula="A = B"
        ariaLabel="Explain test help"
      />
    );
    expect(html).toContain('aria-label="Explain test help"');
    expect(html).not.toContain("data-help-tip=\"popover\"");
  });
});
