/**
 * What Ask the agent writes into the chat: a finding named by a person, or by a name someone chose
 * (a user, a token, a Phoenix key, an OAuth sign-in), goes by its ref alone, so the name never
 * reaches a cloud model in the prompt; the agent reads that finding masked through its tool.
 */
import { describe, expect, it } from "vitest";
import { askAgentText, findingNameForAgent } from "../shell/health";
import type { HealthFinding } from "../types";

const finding = (ref: string, object_kind: string, name: string) => ({ ref, object_kind, name, section: "signin" }) as unknown as HealthFinding;

describe("askAgentText", () => {
  it("leaves personal names out and keeps the others", () => {
    const text = askAgentText([
      finding("hf_user", "user", "Anna Example"),
      finding("hf_token", "token", "Anna's laptop"),
      finding("hf_key", "access_key", "Anna's Claude"),
      finding("hf_grant", "oauth_grant", "Anna's client"),
      finding("hf_sys", "system", "Home Assistant"),
    ]);
    expect(text).not.toMatch(/Anna/);
    for (const ref of ["hf_user", "hf_token", "hf_key", "hf_grant", "hf_sys"]) expect(text).toContain(ref);
    expect(text).toContain("Home Assistant");
  });

  it("names a repair by the scan's scrubbed name, not the fuller one the panel shows", () => {
    const shown = { ...finding("hf_repair", "repair", "Files anyone can download: /config/www/snapshots/"),
      agent_name: "Files anyone can download: <redacted-path>/" } as HealthFinding;
    const text = askAgentText([shown]);
    expect(text).toContain("<redacted-path>");
    expect(text).not.toContain("/config/www");
  });

  it("names an automation, or code from a machine in the home, by ref as the agent reads it", () => {
    const open = { ...finding("hf_hook", "automation", "Anna's garage door"), section: "exposure" } as HealthFinding;
    expect(findingNameForAgent(open)).toBe("hf_hook");
    expect(findingNameForAgent(finding("hf_code", "frontend_code", "192.168.1.50/card.js"))).toBe("hf_code");
    expect(findingNameForAgent({ ...finding("hf_auto", "automation", "Night"), section: "automations" } as HealthFinding)).toBe("Night");
  });
});
