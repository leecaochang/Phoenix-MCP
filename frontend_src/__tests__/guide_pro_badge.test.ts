/**
 * The PRO badge: a Pro-only section's heading carries `{{pro}}`, which the Guide of either edition shows
 * as a small link to the Phoenix MCP Pro page. Search never sees the token.
 */

import { describe, expect, it } from "vitest";
import { topicSections } from "../guide/search";
import { renderTopic } from "../shell/guide";
import { t } from "../i18n";

const BODY = "## Writing {#writing}\n\n### Write files {{pro}} {#file-write}\n\nChanges files.";

describe("the PRO badge", () => {
  it("links to the Pro page in every edition", () => {
    const html = renderTopic(BODY);
    expect(html).not.toContain("{{pro}}");
    const badge = html.match(/<a [^>]*class="phx-guide-link phx-pro-badge"[^>]*>([^<]*)<\/a>/);
    expect(badge).not.toBeNull();
    expect(badge![0]).toContain('data-guide-topic="topic.pro"');
    expect(badge![1]).toBe("PRO");
    // Its name says where it goes, not just "PRO", and is the catalog's.
    expect(badge![0]).toContain(`aria-label="${t("guide.proBadgeName")}"`);
    expect(t("guide.proBadgeName")).toMatch(/Pro/);
    expect(t("guide.proBadgeName")).not.toBe("guide.proBadgeName");
  });

  it("never reaches search text or section headings", () => {
    const sections = topicSections("window.capabilities", "Capabilities", BODY, [], (key) => key);
    expect(JSON.stringify(sections)).not.toContain("{{pro}}");
    expect(sections.some((section) => section.heading?.trim() === "Write files")).toBe(true);
  });
});
