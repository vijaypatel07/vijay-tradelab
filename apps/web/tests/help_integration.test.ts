import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";
import { HELP_LIBRARY } from "@/lib/helpContent";

const SRC_ROOT = path.resolve(__dirname, "../src");

const FORBIDDEN_HOST_TAGS = new Set([
  "a",
  "button",
  "label",
  "option",
  "select",
  "textarea",
  "input",
  "Link",
]);

const COVERAGE_REQUIRED = [
  "app/page.tsx",
  "app/desk/page.tsx",
  "app/chart/page.tsx",
  "app/holdings/page.tsx",
  "app/history/page.tsx",
  "app/markets/page.tsx",
  "app/watchlist/page.tsx",
  "app/journal/page.tsx",
  "app/scanner/page.tsx",
  "app/analytics/page.tsx",
  "app/backtest/page.tsx",
  "app/settings/page.tsx",
  "components/AppShell.tsx",
  "components/PortfolioCreateModal.tsx",
  "components/AuthModal.tsx",
];

function listTsxFiles(dir: string): string[] {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) return listTsxFiles(full);
    return entry.name.endsWith(".tsx") ? [full] : [];
  });
}

function jsxTagName(node: ts.JsxElement | ts.JsxSelfClosingElement, sf: ts.SourceFile): string {
  const tag = ts.isJsxElement(node) ? node.openingElement.tagName : node.tagName;
  return tag.getText(sf);
}

function lineOf(sf: ts.SourceFile, node: ts.Node): number {
  return sf.getLineAndCharacterOfPosition(node.getStart(sf)).line + 1;
}

describe("HelpTip integration invariants", () => {
  it("uses valid topics and never nests triggers inside buttons, links, or labels", () => {
    const problems: string[] = [];

    for (const file of listTsxFiles(SRC_ROOT)) {
      const rel = path.relative(SRC_ROOT, file).replace(/\\/g, "/");
      if (rel === "components/HelpTip.tsx") continue;

      const source = fs.readFileSync(file, "utf8");
      const sf = ts.createSourceFile(
        file,
        source,
        ts.ScriptTarget.Latest,
        true,
        ts.ScriptKind.TSX
      );

      const visit = (node: ts.Node) => {
        if (
          (ts.isJsxSelfClosingElement(node) || ts.isJsxElement(node)) &&
          jsxTagName(node, sf) === "HelpTip"
        ) {
          const location = `${rel}:${lineOf(sf, node)}`;
          const attrs = ts.isJsxElement(node)
            ? node.openingElement.attributes
            : node.attributes;
          const topicAttr = attrs.properties.find(
            (prop): prop is ts.JsxAttribute =>
              ts.isJsxAttribute(prop) && prop.name.getText(sf) === "topic"
          );

          if (topicAttr?.initializer && ts.isStringLiteral(topicAttr.initializer)) {
            const topic = topicAttr.initializer.text;
            if (!(topic in HELP_LIBRARY)) {
              problems.push(`${location}: unknown help topic "${topic}"`);
            }
          }

          let parent: ts.Node | undefined = node.parent;
          while (parent) {
            if (ts.isJsxElement(parent) || ts.isJsxSelfClosingElement(parent)) {
              const hostTag = jsxTagName(parent, sf);
              if (FORBIDDEN_HOST_TAGS.has(hostTag)) {
                problems.push(`${location}: HelpTip nested inside <${hostTag}>`);
              }
            }
            parent = parent.parent;
          }
        }
        ts.forEachChild(node, visit);
      };

      visit(sf);
    }

    expect(problems).toEqual([]);
  });

  it("places HelpTips on every major page, shell, and dialog", () => {
    const counts = new Map<string, number>();

    for (const file of listTsxFiles(SRC_ROOT)) {
      const rel = path.relative(SRC_ROOT, file).replace(/\\/g, "/");
      if (rel === "components/HelpTip.tsx") continue;
      const source = fs.readFileSync(file, "utf8");
      const matches = source.match(/<HelpTip\b/g);
      if (matches) counts.set(rel, matches.length);
    }

    for (const required of COVERAGE_REQUIRED) {
      expect(counts.get(required) ?? 0, `${required} has HelpTip usages`).toBeGreaterThan(0);
    }
  });
});
