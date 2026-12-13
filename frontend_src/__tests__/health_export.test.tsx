/**
 * Exporting Health findings as CSV: the findings the window shows, one line each, in the panel's
 * words; cells a spreadsheet would run as a formula neutralized, every cell quoted, a byte order
 * mark first, and the separator Excel expects for the language. Security Checkup findings go in
 * only when the administrator says so.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const getHealthReport = vi.fn();
const downloads: { blob: Blob; name: string }[] = [];

vi.mock("../api", () => ({
  currentHass: () => null,
  api: new Proxy({}, {
    get: (_target, name) => (name === "getHealthReport" ? (...a: unknown[]) => getHealthReport(...a)
      : name === "getHealthGrant" ? async () => ({ active: false, id: null, expires_at: null, scan: null })
        : name === "getHealthScan" ? async () => ({ running: false, progress: null })
          : async () => ({})),
  }),
}));
vi.mock("../utils/download", () => ({ downloadBlob: (blob: Blob, name: string) => { downloads.push({ blob, name }); } }));

import { HealthProvider } from "../shell/health";
import { HealthFindingsWindow, findingsCsv, findingsReport } from "../views/HealthView";
import { csvCell, csvSeparator, csvText } from "../utils/csv";
import type { HealthFinding, HealthReport } from "../types";

function finding(ref: string, over: Partial<HealthFinding> = {}): HealthFinding {
  return {
    ref, section: "devices", problem: "device_offline", severity: "medium", object_kind: "device", object_id: `dev_${ref}`,
    name: `Device ${ref}`, params: {}, area: null, since: null, evidence: {}, fix: null, manual: null,
    agent_hidden: false, affects: [], ignored: false, new: false, fixable: false, ...over,
  };
}

function report(findings: HealthFinding[]): HealthReport {
  return {
    scan: { id: "s1", started_at: "2026-11-22T08:00:00Z", finished_at: "2026-11-22T08:00:03Z", started_by: "u1", cancelled: false, coverage: {}, excluded: 0 },
    findings, resolved: [], high: 0,
    settings: { battery_high_days: 14, battery_medium_days: 60, battery_empty_level: 10, offline_grace_minutes: 60,
      automation_idle_days: 90, database_window_days: 1, sections: {}, security_enabled: true, instance_id: "", model: "" },
  };
}

/** The lines of a downloaded file, without its byte order mark, split into cells. */
async function lines(blob: Blob): Promise<string[][]> {
  const text = await blob.text();
  return text.replace(/^\ufeff/, "").trimEnd().split("\r\n").map((line) => line.slice(1, -1).split('","'));
}

beforeEach(() => {
  getHealthReport.mockReset();
  downloads.length = 0;
  window.sessionStorage.clear();
});

describe("CSV cells", () => {
  it("quote every cell and neutralize what a spreadsheet would run", () => {
    expect(csvCell("Kitchen")).toBe('"Kitchen"');
    expect(csvCell('say "hi", then')).toBe('"say ""hi"", then"');
    for (const start of ["=", "+", "-", "@", "\t", "\r"]) expect(csvCell(`${start}SUM(A1)`)).toBe(`"'${start}SUM(A1)"`);
    expect(csvCell("a\nb")).toBe('"a\nb"');
  });

  it("use the separator Excel expects beside the number format's decimal separator", () => {
    expect(csvSeparator(".")).toBe(",");
    expect(csvSeparator(",")).toBe(";");
  });

  it("start with a byte order mark and end lines with CRLF", () => {
    const text = csvText(["A", "B"], [["1", "Ölung"]], ";");
    expect(text).toBe('\ufeff"A";"B"\r\n"1";"Ölung"\r\n');
  });
});

describe("Findings as CSV", () => {
  it("writes one line per finding in the panel's words, with the step or the fix, and no evidence", async () => {
    const csv = findingsCsv([
      finding("a", { name: "=HYPERLINK(\"x\")", area: "Garden", since: "2026-11-20T07:05:00Z", manual: "free_space",
        evidence: { secret: "leak" } }),
      finding("b", { problem: "helper_unused", section: "automations", severity: "low", verdict: "expected",
        fix: { kind: "unused_helper", tool: "delete_helper", target: "x" } }),
    ]);
    const rows = await lines(new Blob([csv]));
    expect(rows[0]).toEqual(["ID", "Subject", "Category", "Severity", "Verdict", "Since", "Finding", "Recommended Action", "Area", "Status"]);
    expect(rows[1][0]).toBe("dev_a");
    expect(rows[1][1]).toBe(`'=HYPERLINK(""x"")`);
    expect(rows[1][3]).toBe("Medium");
    expect(rows[1][7]).toBe("Free up disk space on the Home Assistant host.");
    expect(rows[1][5]).toMatch(/^2026-11-2\d \d\d:\d\d$/);
    expect(rows[2][3]).toBe("Probably Fine");
    expect(rows[2][7]).not.toBe("");
    expect(csv).not.toContain("leak");
  });

  it("puts the most serious first, probably fine last, then category and subject", async () => {
    const csv = findingsCsv([
      finding("fine", { severity: "high", verdict: "expected", name: "A" }),
      finding("low", { severity: "low", name: "B" }),
      finding("high2", { severity: "high", name: "Zebra" }),
      finding("high1", { severity: "high", name: "Apple" }),
      finding("med", { severity: "medium", section: "automations", name: "C" }),
    ]);
    expect((await lines(new Blob([csv]))).slice(1).map((row) => row[0])).toEqual(["dev_high1", "dev_high2", "dev_med", "dev_low", "dev_fine"]);
  });

  it("exports what the window shows, ignored ones never, and asks before Security Checkup findings", async () => {
    getHealthReport.mockResolvedValue(report([
      finding("d1"), finding("d2", { ignored: true }),
      finding("s1", { section: "signin", problem: "signin_failed", object_kind: "system", object_id: "signin_failed", name: "Sign-ins" }),
    ]));
    render(<HealthProvider enabled active><HealthFindingsWindow /></HealthProvider>);
    const exportButton = await screen.findByRole("button", { name: "Export" });
    await waitFor(() => expect(exportButton).not.toBeDisabled());
    const csv = async () => {
      fireEvent.click(exportButton);
      fireEvent.click(await screen.findByRole("menuitem", { name: "CSV File" }));
    };
    await csv();
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Include Security Checkup findings?");
    fireEvent.click(screen.getByRole("button", { name: "Exclude" }));
    let rows = await lines(downloads[0].blob);
    expect(rows.slice(1).map((row) => row[0])).toEqual(["dev_d1"]);
    expect(downloads[0].name).toMatch(/^phoenix-health-findings-\d{4}-\d\d-\d\d\.csv$/);

    await csv();
    fireEvent.click(await screen.findByRole("button", { name: "Include" }));
    rows = await lines(downloads[1].blob);
    expect(rows.slice(1).map((row) => row[0]).sort()).toEqual(["dev_d1", "signin_failed"]);
  });

  it("downloads straight away when no Security Checkup finding is shown", async () => {
    getHealthReport.mockResolvedValue(report([finding("d1")]));
    render(<HealthProvider enabled active><HealthFindingsWindow /></HealthProvider>);
    const exportButton = await screen.findByRole("button", { name: "Export" });
    await waitFor(() => expect(exportButton).not.toBeDisabled());
    fireEvent.click(exportButton);
    fireEvent.click(await screen.findByRole("menuitem", { name: "CSV File" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(downloads).toHaveLength(1);
    // The shareable report downloads as Markdown.
    fireEvent.click(exportButton);
    fireEvent.click(await screen.findByRole("menuitem", { name: "Shareable Report" }));
    expect(downloads[1].name).toMatch(/^phoenix-health-report-\d{4}-\d\d-\d\d\.md$/);
  });
});

describe("the shareable report", () => {
  it("replaces names, entity IDs and areas with stand-ins and leaves Security Checkup findings out", () => {
    const text = findingsReport([
      finding("a", { name: "Garden Pump", object_id: "dev_pump", area: "Shed", severity: "high" }),
      finding("b", { section: "automations", problem: "automation_trigger_down", object_kind: "automation", object_id: "morning",
        name: "Morning Lights", params: { trigger: "sensor.garden_motion" }, area: "Shed" }),
      finding("c", { section: "signin", problem: "signin_new_place", name: "Alex", object_id: "user_alex", severity: "high" }),
    ], "2026-12-12");
    expect(text.startsWith("# Home Assistant health report\n\nMade by Phoenix MCP on 2026-12-12.")).toBe(true);
    for (const secret of ["Garden Pump", "dev_pump", "Morning Lights", "garden_motion", "Shed", "Alex"]) expect(text).not.toContain(secret);
    expect(text).toContain("Subject 1");
    expect(text).toContain("Area 1");
    expect(text).toContain("sensor.entity_001");
    // One row per finding kept, after the header and its rule.
    expect(text.trim().split("\n").filter((line) => line.startsWith("|"))).toHaveLength(4);
  });

  it("keeps a backslash before a pipe inside its cell", () => {
    // Markdown reads a backslash as escaping the next character, so a cell boundary is a pipe no backslash escapes.
    const boundaries = (line: string) => {
      let count = 0;
      for (let i = 0; i < line.length; i += 1) {
        if (line[i] === "\\") i += 1;
        else if (line[i] === "|") count += 1;
      }
      return count;
    };
    // An unknown problem is shown as it came.
    const text = findingsReport([finding("a", { problem: "ends\\|here \\\\|too \\" })], "2026-12-12");
    const rows = text.trim().split("\n").filter((line) => line.startsWith("|"));
    expect(rows).toHaveLength(3);
    for (const row of rows) expect(boundaries(row)).toBe(7);
  });
});

