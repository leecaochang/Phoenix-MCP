/**
 * A Health report's model-written text (reasons, causes and the summary) in another language. The
 * server keeps one checked translation per language with the scan; text it could not check stays
 * as written. Applying it to the report itself keeps every view, comparison and export alike.
 */

import type { HealthReport } from "../types";

/** Whether the report holds any text a model wrote. */
export function hasWrittenText(report: HealthReport | null): boolean {
  if (!report?.scan) return false;
  return report.findings.some((f) => !!f.triage?.reason) || !!report.scan.triage?.causes?.length || !!report.summary?.text;
}

/** The report with each model-written text that has a translation replaced by it. */
export function translatedReport(report: HealthReport, texts: Record<string, string>): HealthReport {
  const swap = (text: string): string => texts[text.trim()] ?? text;
  const summary = report.summary;
  const items = summary?.items;
  return {
    ...report,
    findings: report.findings.map((f) => (f.triage?.reason ? { ...f, triage: { ...f.triage, reason: swap(f.triage.reason) } } : f)),
    scan: report.scan && {
      ...report.scan,
      triage: report.scan.triage && {
        ...report.scan.triage,
        causes: report.scan.triage.causes?.map((cause) => ({ ...cause, cause: swap(cause.cause) })),
      },
    },
    summary: summary && {
      ...summary,
      text: items ? summary.text : summary.text.split(/\n\s*\n/).map((part) => swap(part)).join("\n\n"),
      items: items && Object.fromEntries(Object.entries(items).map(([group, list]) =>
        [group, list?.map((item) => ({ ...item, text: swap(item.text) }))])) as typeof items,
    },
  };
}
