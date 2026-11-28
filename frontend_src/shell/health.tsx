/**
 * The Health workspace's shared state: the shared report, this administrator's
 * Health access, the one running scan, the chosen finding, and the consent
 * dialog. It lives at shell level so the toolbar badge, Agent Chat and every
 * Health window see one state, while a closed window's content is unmounted.
 *
 * Starting Health access always goes through the consent dialog. Asking the
 * agent hands finding refs to Agent Chat by a window event, which works for
 * both the panel's chat and the one injected on other pages.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { readSticky, useStickyState, writeSticky } from "../utils/stickySelection";
import { ApiError, api } from "../api";
import { Modal } from "../components/Modal";
import { t } from "../i18n";
import type { HealthFinding, HealthGrant, HealthReport, HealthScanProgress, HealthSettings } from "../types";
import { ActionButton } from "../ui/ActionButton";
import { getDurable } from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, offerHealthPrompt } from "../utils/health_bridge";
import { useLatestRequest } from "../utils/latest_request";


const SCAN_POLL_MS = 2_000;
const GRANT_POLL_MS = 30_000;
export const SEVERITY_ORDER: Record<string, number> = { high: 0, medium: 1, low: 2 };

export interface HealthState {
  enabled: boolean;
  report: HealthReport | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  grant: HealthGrant | null;
  /** Shows the consent dialog; a confirmed consent starts access and, if asked, a scan. */
  requestAccess: (then?: "scan") => void;
  extend: () => Promise<void>;
  end: () => Promise<void>;
  scan: HealthScanProgress | null;
  scanning: boolean;
  startScan: () => Promise<void>;
  cancelScan: () => Promise<void>;
  /** The scan is being cancelled: from the request until its report is read again. */
  cancelling: boolean;
  /** Asks to forget every scan result, for every administrator, then does it. */
  askClear: () => void;
  selectedRef: string | null;
  select: (ref: string | null) => void;
  selected: HealthFinding | null;
  /** The Findings rows in the order the table shows them, open groups' rows included, for Previous and Next Record. */
  setOrder: (keys: string[]) => void;
  /** The row before (-1) or after (1) the chosen one in that order, or null at either end. */
  neighbour: (delta: -1 | 1) => string | null;
  step: (delta: -1 | 1) => void;
  /** Unignored High findings: the toolbar badge; none while a scan runs. */
  highCount: number;
  askAgent: (findings: HealthFinding[]) => Promise<void>;
  ignore: (ref: string, mode: "until_changed" | "seven_days" | "always") => Promise<void>;
  unignore: (ref: string) => Promise<void>;
  /** Overrule the reviewing model's verdict, or with null give the finding back to it. */
  setVerdict: (ref: string, verdict: "expected" | "real" | null) => Promise<void>;
  check: (ref: string) => Promise<void>;
  /** Queue a fix with nothing to choose (mapping the Zigbee mesh) for approval, without the agent. */
  queueFix: (ref: string) => Promise<void>;
  /** Queue one fix for a whole group of findings (removing left-over entities), in as few approvals as it takes. */
  queueGroupFix: (refs: string[]) => Promise<void>;
  /** Approvals this administrator queued from findings, by finding ref, that wait for a decision. */
  queued: Record<string, string>;
  /** The severity Findings shows ("fine" for Probably fine, "" for all), shared with Health Summary's tiles. */
  findingsSeverity: string;
  setFindingsSeverity: (severity: string) => void;
  /** Whether Findings' filters are open; shut, on the toolbar, they do not apply. */
  findingsFiltersOpen: boolean;
  setFindingsFiltersOpen: (open: boolean) => void;
  /** Counts the tiles chosen in Health Summary; each choice clears Findings' other filters. */
  tileChoices: number;
  chooseTile: (severity: string) => void;
  /** Open one approval's Review in the Approvals workspace. */
  reviewApproval: (approvalId: string) => void;
  busy: string | null;
  actionError: string | null;
}

const HealthContext = createContext<HealthState | null>(null);

/** The Health workspace's state; null outside its provider. */
export function useHealth(): HealthState | null {
  return useContext(HealthContext);
}

function message(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback;
}

// Findings named by a person or by a name someone chose; the agent reads them by ref, masked for a cloud model.
const PERSONAL_KINDS = new Set(["user", "token", "access_key", "oauth_grant"]);

/** The prompt Ask Agent sends, naming each finding by ref and, unless the name is personal, by name. */
export function askAgentText(findings: HealthFinding[]): string {
  // The agent gets the name the scan stored, which keeps private values out; the panel may show more.
  const items = findings.map((f) => (PERSONAL_KINDS.has(f.object_kind) ? f.ref
    : t("health.askItem", { ref: f.ref, name: f.agent_name ?? f.name })));
  return findings.length === 1
    ? t("health.askOne", { item: items[0] })
    : t("health.askMany", { count: findings.length, items: items.join("; ") });
}

export function HealthProvider({ enabled, active, children }: { enabled: boolean; active: boolean; children: ReactNode }) {
  const [report, setReport] = useState<HealthReport | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [grant, setGrant] = useState<HealthGrant | null>(null);
  const [scan, setScan] = useState<HealthScanProgress | null>(null);
  const [scanning, setScanning] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  // The chosen finding outlives the panel: a link into Home Assistant closes it, and coming back opens it
  // anew, so it is kept for this browser tab.
  const [selectedRef, setSelectedRef] = useState<string | null>(() => readSticky("health"));
  useEffect(() => { writeSticky("health", selectedRef); }, [selectedRef]);
  const [order, setOrderState] = useState<string[]>([]);
  const setOrder = useCallback((keys: string[]) => {
    setOrderState((prev) => (prev.length === keys.length && prev.every((key, i) => key === keys[i]) ? prev : keys));
  }, []);
  const neighbour = (delta: -1 | 1): string | null => {
    const at = selectedRef ? order.indexOf(selectedRef) : -1;
    return at < 0 ? null : order[at + delta] ?? null;
  };
  // Findings' filters outlive a reload of the page, kept for this tab.
  const [findingsSeverity, setFindingsSeverity] = useStickyState("health:severity", "");
  const [findingsFiltersOpen, setFindingsFiltersOpen] = useStickyState("health:filtersOpen", false);
  const [tileChoices, setTileChoices] = useState(0);
  // What the consent dialog goes on to do once access starts: a scan, the question Follow Up was asked, or the
  // finding Check Again was asked to check.
  const [consent, setConsent] = useState<null | { then?: "scan"; ask?: HealthFinding[]; check?: string }>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [queued, setQueued] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const latest = useLatestRequest();
  const grantRef = useRef<HealthGrant | null>(null);
  grantRef.current = grant;

  const refresh = useCallback((): Promise<void> => {
    const isLatest = latest();
    setLoading(true);
    return api.getHealthReport().then((next) => {
      if (!isLatest()) return;
      setReport(next);
      setError(null);
    }).catch((e) => {
      if (isLatest()) setError(message(e, t("health.loadFailed")));
    }).finally(() => { if (isLatest()) setLoading(false); });
  }, [latest]);

  const applyGrant = useCallback((next: HealthGrant | null) => {
    setGrant(next);
    if (next?.scan) { setScan(next.scan); setScanning(true); }
    window.dispatchEvent(new CustomEvent(HEALTH_GRANT_EVENT, { detail: next }));
  }, []);

  const refreshGrant = useCallback(() => {
    if (!enabled) { applyGrant(null); return; }
    api.getHealthGrant().then(applyGrant).catch(() => applyGrant(null));
  }, [enabled, applyGrant]);

  // The report is shared and readable while Health is off; access needs it on. It is read once
  // at start for the toolbar badge, and again whenever the workspace is shown.
  useEffect(() => { if (active || enabled) refresh(); }, [active, enabled, refresh]);
  useEffect(() => {
    if (!active) return undefined;
    refreshGrant();
    const timer = window.setInterval(refreshGrant, GRANT_POLL_MS);
    return () => window.clearInterval(timer);
  }, [active, refreshGrant]);

  // Follow a running scan; when it ends, read the new report, and only then leave the scanning view,
  // so the last results never show for a moment before the new ones.
  useEffect(() => {
    if (!scanning) return undefined;
    let ending = false;
    const finish = async () => {
      ending = true;
      await refresh();
      setScanning(false);
      setCancelling(false);
      // A scan that stopped early also ended Health access.
      refreshGrant();
    };
    const timer = window.setInterval(() => {
      if (ending) return;
      api.getHealthScan().then((state) => {
        if (ending) return;
        if (state.progress) setScan(state.progress);
        if (!state.running) void finish();
      }).catch(() => { if (!ending) void finish(); });
    }, SCAN_POLL_MS);
    return () => window.clearInterval(timer);
  }, [scanning, refresh, refreshGrant]);

  /** The Health account and model from Settings, read when used so a change there applies at once. */
  const healthModel = useCallback(async (): Promise<Pick<HealthSettings, "instance_id" | "model">> => {
    try {
      const settings = await api.getHealthSettings();
      return { instance_id: settings.instance_id ?? "", model: settings.model ?? "" };
    } catch {
      return { instance_id: "", model: "" };
    }
  }, []);

  const startScan = useCallback(async () => {
    setActionError(null);
    const durable = getDurable();
    try {
      // The server reviews with the Health Settings model, else this Agent Chat account and model.
      const state = await api.startHealthScan(durable.instanceId, durable.model);
      setScan(state.progress);
      setScanning(true);
    } catch (e) {
      // A scan refused for want of a model says why under Last scan, and Health access has ended.
      if (!(e instanceof ApiError && e.messageKey === "adminError.healthNoModel")) {
        setActionError(message(e, t("health.scanFailed")));
      }
      refresh();
      refreshGrant();
    }
  }, [refresh, refreshGrant]);

  /** Hand Agent Chat a prompt about these findings under this access, on the Health model, and open it. */
  const sendAsk = useCallback(async (grantId: string, expiresAt: HealthGrant["expires_at"], findings: HealthFinding[]) => {
    const chosen = await healthModel();
    offerHealthPrompt({
      grantId, expiresAt, text: askAgentText(findings),
      ...(chosen.instance_id ? { instanceId: chosen.instance_id, model: chosen.model || undefined } : {}),
    });
    window.dispatchEvent(new CustomEvent("phx-open-agentcli", { detail: {} }));
  }, [healthModel]);

  const confirmConsent = useCallback(async () => {
    const then = consent?.then;
    const ask = consent?.ask;
    const check = consent?.check;
    setBusy("grant");
    setActionError(null);
    try {
      const granted = await api.startHealthGrant();
      applyGrant(granted);
      setConsent(null);
      if (then === "scan") await startScan();
      // Agreeing to access was the user's way to ask: the question goes on at once, under the new access.
      if (ask && granted?.active && granted.id) await sendAsk(granted.id, granted.expires_at, ask);
      if (check && granted?.active) { await api.checkHealthFinding(check); refresh(); }
    } catch (e) {
      setActionError(message(e, t("health.grantFailed")));
    } finally {
      setBusy(null);
    }
  }, [consent, applyGrant, startScan, sendAsk, refresh]);

  const run = useCallback(async (name: string, work: () => Promise<unknown>) => {
    setBusy(name);
    setActionError(null);
    try {
      await work();
    } catch (e) {
      setActionError(message(e, t("health.actionFailed")));
    } finally {
      setBusy(null);
    }
  }, []);

  const askAgent = useCallback(async (findings: HealthFinding[]) => {
    const current = grantRef.current;
    // Without access, the consent dialog asks first and then sends this question itself.
    if (!current?.active || !current.id) { setConsent({ ask: findings }); return; }
    await sendAsk(current.id, current.expires_at, findings);
  }, [sendAsk]);

  const selected = useMemo(
    () => report?.findings.find((f) => f.ref === selectedRef) ?? null,
    [report, selectedRef],
  );

  const value: HealthState = {
    enabled,
    report,
    loading,
    error,
    refresh,
    grant,
    requestAccess: (then) => setConsent({ then }),
    extend: () => run("extend", async () => applyGrant(await api.changeHealthGrant("extend"))),
    end: () => run("end", async () => applyGrant(await api.changeHealthGrant("end"))),
    scan,
    scanning,
    startScan: () => (grant?.active ? startScan() : Promise.resolve(setConsent({ then: "scan" }))),
    // Cancelling also ends Health access; the scanning view says so until the scan is wrapped up.
    cancelScan: async () => {
      setCancelling(true);
      let sent = false;
      await run("cancel", async () => { await api.cancelHealthScan(); sent = true; refreshGrant(); });
      // A refused cancel leaves the scan running, and the button as it was.
      if (!sent) setCancelling(false);
    },
    cancelling,
    askClear: () => setConfirmClear(true),
    selectedRef,
    select: setSelectedRef,
    selected,
    setOrder,
    neighbour,
    step: (delta) => { const next = neighbour(delta); if (next) setSelectedRef(next); },
    // A running scan's results are not in yet: the last scan's count would say something no longer known. When the
    // scan ends, finished or not, the count is that of the results then shown, new or the ones it kept.
    highCount: enabled && !scanning ? report?.high ?? 0 : 0,
    askAgent,
    ignore: (ref, mode) => run(`ignore:${ref}`, async () => { await api.ignoreHealthFinding(ref, mode); refresh(); }),
    unignore: (ref) => run(`unignore:${ref}`, async () => { await api.unignoreHealthFinding(ref); refresh(); }),
    setVerdict: (ref, verdict) => run(`verdict:${ref}`, async () => {
      if (verdict) await api.setHealthVerdict(ref, verdict); else await api.clearHealthVerdict(ref);
      refresh();
    }),
    // Without access, the consent dialog asks first and then checks this finding itself.
    check: (ref) => (grant?.active
      ? run(`check:${ref}`, async () => { await api.checkHealthFinding(ref); refresh(); })
      : Promise.resolve(setConsent({ check: ref }))),
    queueFix: (ref) => (grant?.active
      ? run(`fix:${ref}`, async () => {
        const { outcome, approval_id: approvalId } = await api.queueHealthFix(ref);
        if (outcome === "pending_approval") setQueued((now) => ({ ...now, [ref]: approvalId ?? "" }));
        refresh();
      })
      : Promise.resolve(setConsent({}))),
    queueGroupFix: (refs) => (grant?.active
      ? run(`group:${refs[0] ?? ""}`, async () => {
        const { queued: calls } = await api.queueHealthGroupFix(refs);
        const next: Record<string, string> = {};
        let at = 0;
        // Each queued call covers the next `count` findings, in the order they were sent.
        for (const call of calls) {
          if (call.outcome === "pending_approval") for (const ref of refs.slice(at, at + call.count)) next[ref] = call.approval_id ?? "";
          at += call.count;
        }
        setQueued((now) => ({ ...now, ...next }));
        refresh();
      })
      : Promise.resolve(setConsent({}))),
    queued,
    findingsSeverity,
    setFindingsSeverity,
    findingsFiltersOpen,
    setFindingsFiltersOpen,
    tileChoices,
    chooseTile: (severity) => { setFindingsSeverity(severity); setFindingsFiltersOpen(true); setTileChoices((n) => n + 1); },
    reviewApproval: (approvalId) => {
      const url = `/phoenix-mcp/approvals/${encodeURIComponent(approvalId)}`;
      window.history.pushState(null, "", url);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    },
    busy,
    actionError,
  };

  return (
    <HealthContext.Provider value={value}>
      {children}
      {confirmClear && (
        <Modal titleId="health-clear-title" onClose={() => setConfirmClear(false)} overWorkspace>
          <h3 className="modal-title" id="health-clear-title">{t("health.clearTitle")}</h3>
          <p className="modal-body-text">{t("health.clearBody")}</p>
          <div className="modal-actions">
            <button type="button" className="btn btn-outline btn-sm" onClick={() => setConfirmClear(false)}>{t("common.cancel")}</button>
            <ActionButton icon="clearList" label={t("health.clearResults")} className="btn btn-danger btn-sm"
              onClick={() => { setConfirmClear(false); void run("clear", async () => { await api.clearHealthResults(); setSelectedRef(null); await refresh(); }); }} />
          </div>
        </Modal>
      )}
      {consent && (
        <Modal titleId="health-consent-title" onClose={busy === "grant" ? undefined : () => setConsent(null)} overWorkspace>
          <h3 className="modal-title" id="health-consent-title">{t("health.consentTitle")}</h3>
          <p className="modal-body-text">{t("health.consentIntro")}</p>
          <ul className="phx-health-consent">
            <li>{t("health.consentRead")}</li>
            <li>{t("health.consentSecurity")}</li>
            <li>{t("health.consentWrite")}</li>
            <li>{t("health.consentTime")}</li>
            <li>{t("health.consentAudit")}</li>
          </ul>
          {actionError && <div className="banner banner-error" role="alert">{actionError}</div>}
          <div className="modal-actions">
            <ActionButton icon="undo" label={t("settings.cancel")} className="btn btn-outline btn-sm" onClick={() => setConsent(null)} busy={busy === "grant"} />
            <ActionButton icon="check" label={t("health.consentAgree")} className="btn btn-primary btn-sm" onClick={() => void confirmConsent()} busy={busy === "grant"} />
          </div>
        </Modal>
      )}
    </HealthContext.Provider>
  );
}
