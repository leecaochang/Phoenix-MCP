/**
 * Recorded Data in a conversation record: recorded data is laid out as YAML once per value, not on every
 * render of the row that holds it, and data too large to lay out quickly is shown as written.
 */

import { describe, it, expect, vi, afterEach } from "vitest";
import { render } from "@testing-library/react";
import yaml from "js-yaml";
import { MAX_READABLE_DATA, OPERATION_KEYS, TextEvidence, readableData } from "../components/ConversationRecord";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";

afterEach(() => { vi.restoreAllMocks(); });

describe("readable recorded data", () => {
  it("opens JSON held in text and lays it out as YAML", () => {
    expect(readableData({ content: [{ type: "text", text: "{\"state\": \"on\"}" }] }))
      .toBe("content:\n  - type: text\n    text:\n      state: 'on'");
  });

  it("shows data larger than the limit as written, without parsing it", () => {
    const big = { content: [{ type: "text", text: JSON.stringify({ rows: "x".repeat(5 * 1024 * 1024) }) }] };
    const written = JSON.stringify(big, null, 2);
    expect(written.length).toBeGreaterThan(MAX_READABLE_DATA);
    const parse = vi.spyOn(JSON, "parse");
    const dump = vi.spyOn(yaml, "dump");
    expect(readableData(big)).toBe(written);
    expect(parse).not.toHaveBeenCalled();
    expect(dump).not.toHaveBeenCalled();
  });

  it("lays out a value once however often its row renders", () => {
    const value = { content: [{ type: "text", text: "{\"state\": \"on\"}" }] };
    const dump = vi.spyOn(yaml, "dump");
    const { rerender, container } = render(<TextEvidence value={value} code />);
    rerender(<TextEvidence value={value} code />);
    rerender(<TextEvidence value={value} code />);
    expect(dump).toHaveBeenCalledTimes(1);
    expect(container.querySelector("pre")?.textContent).toContain("state: 'on'");
    rerender(<TextEvidence value={{ ...value }} code />);
    expect(dump).toHaveBeenCalledTimes(2);
  });
});

describe("what a recorded tool call is called", () => {
  it("names only tools Phoenix has, in words the catalog has", () => {
    expect(Object.keys(OPERATION_KEYS).filter((name) => !(name in en.guideTools.summary))).toEqual([]);
    const words = en.panel.conversations.operation as Record<string, string>;
    expect(Object.values(OPERATION_KEYS).filter((key) => !words[key.split(".").pop()!])).toEqual([]);
  });
});
