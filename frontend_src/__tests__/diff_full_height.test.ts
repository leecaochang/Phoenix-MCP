/**
 * Before and After never scroll on their own in Comparison or Review: the window scrolls both, so the
 * two sides stay level while they are compared. jsdom lays nothing out, so this reads the stylesheet
 * and the class each window puts around its diff.
 */
import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

const css = readFileSync("frontend_src/phoenix-mcp-panel.css", "utf8");
const WRAPPERS = { "change-detail-body": "frontend_src/views/ChangesView.tsx", "phx-review-change": "frontend_src/views/ApprovalsView.tsx" };

it.each(Object.entries(WRAPPERS))("lifts the height limit of the line and code views inside .%s", (wrapper, view) => {
  expect(readFileSync(view, "utf8")).toContain(`className="${wrapper}"`);
  const rules = [...css.matchAll(/^:is\(([^)]*)\) (\.yaml-\w+) \{ ([^}]*) \}$/gm)].filter((rule) => rule[1].split(", ").includes(`.${wrapper}`));
  expect(Object.fromEntries(rules.map((rule) => [rule[2], rule[3]]))).toEqual({
    ".yaml-pre": "max-height: none;", ".yaml-editor": "--code-mirror-max-height: none;",
  });
});
