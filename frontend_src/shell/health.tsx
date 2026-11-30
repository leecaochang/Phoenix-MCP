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
import { displayedLanguage, t } from "../i18n";
import type { HealthFinding, HealthGrant, HealthReport, HealthScanProgress, HealthTranslation } from "../types";
import { ActionButton } from "../ui/ActionButton";
import { getDurable } from "../utils/agentcli_state";
import { HEALTH_GRANT_EVENT, offerHealthPrompt } from "../utils/health_bridge";
import { hasWrittenText, translatedReport } from "../utils/health_translation";
import { useLatestRequest, useNewestAnswer } from "../utils/latest_request";
import { usePanelDataOrNull } from "./PanelData";


const SCAN_POLL_MS = 2_000;
const GRANT_POLL_MS = 30_000;
export const SEVERITY_ORDER: Record<string, number> = { high: 0, medium: 1, low: 2 };

export interface HealthState {
  enabled: boolean;
  /** The kill switch is on: no scan or access runs, and the server refuses every action that needs one. */
  stopped: boolean;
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
  /** The panel language the review models wrote this report's reasons, causes and summary in. */
  writtenIn: string;
  /** That text in the language the panel shows, when someone had it translated; null otherwise. */
  translation: HealthTranslation | null;
  /** The panel shows another language than the review's, and its text has not been translated into it. */
  canTranslate: boolean;
  /** Translate the review's text into the language the panel shows; asks for Health access first without it. */
  translate: () => Promise<void>;
  /** Show the review's text as written, though a translation exists. */
  showingOriginal: boolean;
  setShowingOriginal: (original: boolean) => void;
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

/** Answers that say there is nothing here for this reader; any other failure may be gone by the next read. */
const GRANT_REFUSED: ReadonlySet<unknown> = new Set([401, 403, 404]);
/** A scan read is also refused while Health Checkup is turned off. */
const SCAN_REFUSED: ReadonlySet<unknown> = new Set([401, 403, 404, 409]);
const statusOf = (e: unknown): unknown => (e as { status?: unknown } | null)?.status;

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
  // What the consent dialog goes on to do once you agree, when access was off: a scan, a Follow Up, or the check,
  // translation or fix that was asked for. Under running access each of them goes on at once.
  const [consent, setConsent] = useState<null | { then?: "scan"; ask?: HealthFinding[]; check?: string; translate?: boolean;
    fix?: string; groupFix?: string[] }>(null);
  const [showingOriginal, setShowingOriginal] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [queued, setQueued] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const latest = useLatestRequest();
  const stopped = !!usePanelDataOrNull()?.settings?.kill_switch;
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

  // Access answers can arrive out of order. A read counts only when no later read has answered and no
  // change of access began or finished since it was sent, so it neither revives nor ends access that it
  // knows nothing of.
  const newestRead = useNewestAnswer();
  const grantChanges = useRef(0);
  useEffect(() => () => { grantChanges.current += 1; }, []);
  const refreshGrant = useCallback(() => {
    const newest = newestRead();
    if (!enabled || stopped) { newest(); applyGrant(null); return; }
    const changes = grantChanges.current;
    const current = () => changes === grantChanges.current && newest();
    api.getHealthGrant().then((next) => { if (current()) applyGrant(next); })
      // A failed read changes nothing: the access may well still run.
      .catch((e) => { if (GRANT_REFUSED.has(statusOf(e)) && current()) applyGrant(null); });
  }, [enabled, stopped, applyGrant, newestRead]);
  /** Start, extend or end access: the newest change's answer stands over any read. */
  const changeGrant = useCallback(async (change: () => Promise<HealthGrant>): Promise<HealthGrant> => {
    const mine = ++grantChanges.current;
    const next = await change();
    if (mine === grantChanges.current) {
      grantChanges.current += 1;
      applyGrant(next);
    }
    return next;
  }, [applyGrant]);

  // The report is shared and readable while Health is off; access needs it on. It is read once
  // at start for the toolbar badge, and again whenever the workspace is shown or the panel's
  // language changes, since Home Assistant's own repair texts come back in that language.
  const language = displayedLanguage();
  useEffect(() => { if (active || enabled) refresh(); }, [active, enabled, refresh, language]);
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
    let disposed = false;
    const finish = async () => {
      ending = true;
      await refresh();
      if (disposed) return;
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
      })
        // The scan runs on whether or not this read arrives, so it is read again; a refusal ends the watch.
        .catch((e) => { if (!ending && SCAN_REFUSED.has(statusOf(e))) void finish(); });
    }, SCAN_POLL_MS);
    return () => { disposed = true; ending = true; window.clearInterval(timer); };
  }, [scanning, refresh, refreshGrant]);

  // The kill switch cancels a running scan and ends every access, so neither is waited for.
  useEffect(() => {
    if (!stopped) return;
    refreshGrant();
    setConsent(null);
    if (!scanning) return;
    setScanning(false);
    setCancelling(false);
    void refresh();
  }, [stopped, scanning, refresh, refreshGrant]);

  const startScan = useCallback(async () => {
    setActionError(null);
    const durable = getDurable();
    try {
      // The server reviews with the Health Settings model, else this Agent Chat account and model.
      const state = await api.startHealthScan(durable.instanceId, durable.model);
      setScan(state.progress);
      setScanning(true);
    } catch (e) {
      // Access that ended since the panel last read it asks for consent, as access that was off does.
      if (e instanceof ApiError && e.messageKey === "adminError.healthNoGrant") {
        setConsent({ then: "scan" });
        refreshGrant();
        return;
      }
      // A scan refused for want of a model says why under Last scan, and Health access has ended.
      if (!(e instanceof ApiError && e.messageKey === "adminError.healthNoModel")) {
        setActionError(message(e, t("health.scanFailed")));
      }
      refresh();
      refreshGrant();
    }
  }, [refresh, refreshGrant]);

  /** Translate the review's text into the panel's language with the Health Settings model, else Agent Chat's. */
  const sendTranslate = useCallback(async () => {
    const durable = getDurable();
    await api.translateHealth(durable.instanceId, durable.model);
    setShowingOriginal(false);
    await refresh();
  }, [refresh]);

  /** Queue one finding's fix for approval, under live access. */
  const sendFix = useCallback(async (ref: string) => {
    const { outcome, approval_id: approvalId } = await api.queueHealthFix(ref);
    if (outcome === "pending_approval") setQueued((now) => ({ ...now, [ref]: approvalId ?? "" }));
    refresh();
  }, [refresh]);

  /** Queue a group's shared fix, in as few approvals as it takes, under live access. */
  const sendGroupFix = useCallback(async (refs: string[]) => {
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
  }, [refresh]);

  const confirmConsent = useCallback(async () => {
    const then = consent?.then;
    const ask = consent?.ask;
    // Agent Chat opens on this click, while it is still the user's gesture: a chat popped out into its own
    // window can only be brought forward then. The question follows once access has started; the chat takes it
    // when it arrives, or as it mounts.
    if (ask) window.dispatchEvent(new CustomEvent("phx-open-agentcli", { detail: {} }));
    const check = consent?.check;
    const translateNext = consent?.translate;
    const fix = consent?.fix;
    const groupFix = consent?.groupFix;
    setBusy("grant");
    setActionError(null);
    try {
      // Access the panel thought was off may have started elsewhere since (the copy here can be up to a poll old):
      // then the scan or the question goes on under it, so access and the fixes waiting under it carry on.
      // Otherwise agreeing starts access first.
      const fresh = then === "scan" || ask ? await api.getHealthGrant().catch(() => null) : null;
      const granted = fresh?.active ? fresh : await changeGrant(api.startHealthGrant);
      setConsent(null);
      if (then === "scan") await startScan();
      // Agreeing to access was the user's way to ask: the question goes on at once, under the new access.
      if (ask && granted?.active && granted.id) offerHealthPrompt({ grantId: granted.id, text: askAgentText(ask) });
      if (check && granted?.active) { await api.checkHealthFinding(check); refresh(); }
      if (translateNext && granted?.active) { setBusy("translate"); await sendTranslate(); }
      if (fix && granted?.active) await sendFix(fix);
      if (groupFix && granted?.active) await sendGroupFix(groupFix);
    } catch (e) {
      setActionError(message(e, t("health.grantFailed")));
    } finally {
      setBusy(null);
    }
  }, [consent, changeGrant, startScan, refresh, sendTranslate, sendFix, sendGroupFix]);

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

  // Follow Up under running access goes straight to Agent Chat, opened on the click itself; the question follows once
  // the server confirms the access (the copy here can be up to a poll old). Without access, the consent dialog asks
  // first and then sends the question itself.
  const askAgent = useCallback(async (findings: HealthFinding[]) => {
    if (!grant?.active) { setConsent({ ask: findings }); return; }
    window.dispatchEvent(new CustomEvent("phx-open-agentcli", { detail: {} }));
    const fresh = await api.getHealthGrant().catch(() => null);
    if (fresh?.active && fresh.id) { offerHealthPrompt({ grantId: fresh.id, text: askAgentText(findings) }); return; }
    refreshGrant();
    setConsent({ ask: findings });
  }, [grant, refreshGrant]);

  // The review's text in the panel's language when it was translated, unless the reader asked for it as written.
  const writtenIn = report?.scan?.language ?? "en";
  const translation = report?.translation ?? null;
  const shown = useMemo(
    () => (report && translation && !showingOriginal ? translatedReport(report, translation.texts) : report),
    [report, translation, showingOriginal],
  );
  const canTranslate = !translation && writtenIn !== language && hasWrittenText(report);

  const selected = useMemo(
    () => shown?.findings.find((f) => f.ref === selectedRef) ?? null,
    [shown, selectedRef],
  );

  const value: HealthState = {
    enabled,
    stopped,
    report: shown,
    loading,
    error,
    refresh,
    grant,
    requestAccess: (then) => setConsent({ then }),
    extend: () => run("extend", () => changeGrant(() => api.changeHealthGrant("extend"))),
    end: () => run("end", () => changeGrant(() => api.changeHealthGrant("end"))),
    scan,
    scanning,
    // Consent is asked only to start access: under running access the scan starts at once.
    startScan: () => (grant?.active ? run("scan", startScan) : Promise.resolve(setConsent({ then: "scan" }))),
    // Cancelling also ends Health access; the scanning view says so until the scan is wrapped up.
    cancelScan: async () => {
      setCancelling(true);
      let sent = false;
      await run("cancel", async () => { await api.cancelHealthScan(); sent = true; refreshGrant(); });
      // A refused cancel leaves the scan running, and the button as it was.
      if (!sent) setCancelling(false);
    },
    cancelling,
    writtenIn,
    translation,
    canTranslate,
    translate: () => (grant?.active
      ? run("translate", sendTranslate)
      : Promise.resolve(setConsent({ translate: true }))),
    showingOriginal,
    setShowingOriginal,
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
    // Without access, the consent dialog asks first and then queues the fix itself.
    queueFix: (ref) => (grant?.active ? run(`fix:${ref}`, () => sendFix(ref)) : Promise.resolve(setConsent({ fix: ref }))),
    queueGroupFix: (refs) => (grant?.active
      ? run(`group:${refs[0] ?? ""}`, () => sendGroupFix(refs))
      : Promise.resolve(setConsent({ groupFix: refs }))),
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
            <ActionButton icon="undo" label={t("common.cancel")} className="btn btn-outline btn-sm" onClick={() => setConfirmClear(false)} />
            <ActionButton icon="clearList" label={t("health.clearResults")} className="btn btn-danger btn-sm"
              onClick={() => { setConfirmClear(false); void run("clear", async () => { await api.clearHealthResults(); setSelectedRef(null); await refresh(); }); }} />
          </div>
        </Modal>
      )}
      {consent && (
        <Modal titleId="health-consent-title" onClose={busy === "grant" ? undefined : () => setConsent(null)} overWorkspace>
          <h3 className="modal-title" id="health-consent-title">{t(consent.then === "scan" ? "health.consentScanTitle" : consent.ask ? "health.consentAskTitle" : "health.consentTitle")}</h3>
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
            <ActionButton icon={consent.then === "scan" ? "scan" : consent.ask ? "followUp" : "check"}
              label={t(consent.then === "scan" ? "health.scanStart" : consent.ask ? "health.toolAsk" : "health.consentAgree")}
              className="btn btn-primary btn-sm" onClick={() => void confirmConsent()} busy={busy === "grant"} />
          </div>
        </Modal>
      )}
    </HealthContext.Provider>
  );
}
