import { BusyInput, BusySelect } from "../components/BusyButton";
import { createContext, Fragment, memo, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type ReactNode, type RefObject } from "react";
import type { AccessKeyRecord, EntityTree as EntityTreeData, PatchAccessKeyBody, PermissionTree } from "../types";
import { api } from "../api";
import { Loading, ErrorMsg, StatusRegion } from "../components/common";
import type { LinkScope } from "../components/MesaProfileLink";
import { Modal, ModalHeader } from "../components/Modal";
import { RawAccessKeyDisplay } from "../components/AccessKeyCreate";
import { ConnectInstructions } from "../components/ConnectInstructions";
import { CapabilityMatrix, CAP_NAMES, capLabel, capModeLabel } from "../components/CapabilityMatrix";
import type { EsphomeAvailability } from "../components/CapabilityMatrix";
import { PersonaPicker } from "../components/PersonaPicker";
import { AccessKeyNotes } from "../components/AccessKeyNotes";
import { AccessKeyOAuth, announceOAuthChange } from "../components/AccessKeyOAuth";
import { RateLimitConfig } from "../components/RateLimitConfig";
import { PassThroughNotice } from "../components/PassThroughNotice";
import { useCompanionDomains } from "../utils/companion_reach";
import { EntityTree, rememberEntityTree } from "../components/EntityTree";
import { PermissionSummary } from "../components/PermissionSummary";
import { ProfileEditor } from "./MesaView";
import { t, tn } from "../i18n";
import { tPlain, tRich } from "../i18n/rich";
import { useToolbarTools, type ToolGroup } from "../shell/tools";
import type { MenuEntry } from "../ui/Menu";
import { InlineConfirm } from "../ui/InlineConfirm";
import { ActionButton } from "../ui/ActionButton";
import { Icon } from "../ui/Icon";
import { isImeKey } from "../utils/ime";

// Whether an access key change alters which tools the MCP client is shown (tools/list),
// which is the only kind of change that requires a connected agent to reconnect.
// A capability only changes the announced set when it crosses the deny boundary: a
// cap-tied tool is announced whenever its cap is not "deny", so switching between
// allow and confirm (per-request gating, enforced live) does NOT need a reconnect.
// pass_through and announce_all_tools change the announced set wholesale. Persona
// changes surface here as capability changes. Write scope (any Write in the tree)
// announces the control tools, so a tree edit that adds the first Write or removes
// the last one changes the set too.
function hasWriteScope(k: AccessKeyRecord): boolean {
  // The server's access_key_has_write_scope, which tools/list follows.
  const tree = k.permissions;
  return k.pass_through || [tree.domains, tree.devices, tree.entities].some((nodes) => Object.values(nodes).some((n) => n?.state === "GREEN"));
}

function toolGatingChanged(a: AccessKeyRecord, b: AccessKeyRecord): boolean {
  const capCrossedDeny = CAP_NAMES.some((c) => (a[c] === "deny") !== (b[c] === "deny"));
  return capCrossedDeny || a.pass_through !== b.pass_through || a.announce_all_tools !== b.announce_all_tools
    || hasWriteScope(a) !== hasWriteScope(b);
}

// The destructive actions on a key, each behind its own inline confirmation.
// Exactly one can be open or in flight at a time; see the `action` state below.
type AccessKeyAction = "revoke" | "rotate" | "passThrough" | "clearPerms";

function RotatedAccessKeyModal({ rawAccessKey, accessKeyName, accessKeyId, oauthEnabled, onClose }: { rawAccessKey: string; accessKeyName: string; accessKeyId: string; oauthEnabled: boolean; onClose: () => void }) {
  const [closeEnabled, setCloseEnabled] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    timerRef.current = setTimeout(() => setCloseEnabled(true), 3000);
    return () => { if (timerRef.current) clearTimeout(timerRef.current); };
  }, []);

  return (
    <Modal titleId="rotated-access-key-title" onClose={closeEnabled ? onClose : undefined} overWorkspace dismiss="escape">
      <ModalHeader id="rotated-access-key-title" title={t("accessKeys.accessKeyRotatedTitle", { name: accessKeyName })}
        closeLabel={t("common.close")} onClose={onClose} closeDisabled={!closeEnabled}
        closeTitle={closeEnabled ? undefined : t("accessKeys.waitBeforeClose")} />
      <RawAccessKeyDisplay
        rawAccessKey={rawAccessKey}
        note={<p>{tRich("accessKeys.rotatedNote", { strong: (c) => <strong>{c}</strong> })}</p>}
      />
      <p className="modal-body-text">{t("accessKeys.rotatedBanner")}</p>
      <details className="phx-fold connect-details">
        <summary>{t("accessKeys.helpConnect")}</summary>
        <ConnectInstructions accessKey={rawAccessKey} accessKeyName={accessKeyName} accessKeyId={accessKeyId} oauthEnabled={oauthEnabled} />
      </details>
      <div className="modal-actions">
        <ActionButton icon="close" label={closeEnabled ? t("common.close") : t("accessKeys.closeCountdown")} className="btn btn-outline btn-sm"
          onClick={onClose} disabled={!closeEnabled} title={closeEnabled ? undefined : t("accessKeys.waitBeforeClose")} />
      </div>
    </Modal>
  );
}

export function ToolAnnouncementToggle({ accessKey, onUpdate }: { accessKey: AccessKeyRecord; onUpdate: (t: AccessKeyRecord) => void }) {
  const [saving, setSaving] = useState(false);
  // A Home Companion key always gets only its own tools; the server refuses this setting.
  const companion = accessKey.persona === "home_companion";
  const [error, setError] = useState<string | null>(null);
  async function patch(body: PatchAccessKeyBody) {
    setSaving(true);
    setError(null);
    try {
      const updated = await api.patchAccessKey(accessKey.id, body);
      onUpdate(updated);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.updateFailed"));
    } finally {
      setSaving(false);
    }
  }

  // What each setting does is in Help, and read out with the control.
  return (
    <>
      {error && <div role="alert" className="banner banner-error mb-8">{error}</div>}
      <div className="toggle-row" data-help={companion ? "accessKeys.companionUnavailable" : "accessKeys.announceAllHelp"} data-guide="window.keySettings#announce-all">
        <div className="toggle-label">
          <span>{t("accessKeys.announceAllLabel")}</span>
        </div>
        <label className="toggle-switch">
          <BusyInput
            type="checkbox"
            aria-label={t("accessKeys.announceAllLabel")}
            aria-description={companion ? t("accessKeys.companionUnavailable") : t("accessKeys.announceAllHelp")}
            data-help={companion ? "accessKeys.companionUnavailable" : "accessKeys.announceAllHelp"}
            checked={!!accessKey.announce_all_tools}
            busy={saving}
            disabled={companion}
            onChange={(e) => patch({ announce_all_tools: e.target.checked })}
          />
          <span className="toggle-switch-track" />
        </label>
      </div>
      <div className="toggle-row" data-help="help.inlineWait" data-guide="window.keySettings#inline-wait">
        <div className="toggle-label">
          <span>{t("accessKeys.inlineWaitLabel")}</span>
        </div>
        <BusySelect
          className="input input-auto"
          aria-label={t("accessKeys.inlineWaitAria")}
          aria-description={t("help.inlineWait")}
          data-help="help.inlineWait"
          value={accessKey.confirm_inline_wait_seconds ?? 0}
          busy={saving}
          onChange={(e) => patch({ confirm_inline_wait_seconds: Number(e.target.value) })}
        >
          <option value={0}>{t("accessKeys.inlineWaitOff")}</option>
          {inlineWaitOptions(accessKey.confirm_inline_wait_seconds ?? 0).map((s) => (
            <option key={s} value={s}>{t("accessKeys.secondsOption", { s })}</option>
          ))}
        </BusySelect>
      </div>
      {/* Only pass-through keys use Assist exposure; scoped keys use the Permissions tree. */}
      {accessKey.pass_through && (
        <div className="toggle-row" data-help="accessKeys.assistExposureHelp" data-guide="window.keySettings#assist-exposure">
          <div className="toggle-label">
            <span>{t("accessKeys.assistExposureLabel")}</span>
          </div>
          <label className="toggle-switch">
            <BusyInput
              type="checkbox"
              aria-label={t("accessKeys.assistExposureLabel")}
              aria-description={t("accessKeys.assistExposureHelp")}
              data-help="accessKeys.assistExposureHelp"
              checked={!!accessKey.use_assist_exposure}
              busy={saving}
              onChange={(e) => patch({ use_assist_exposure: e.target.checked })}
            />
            <span className="toggle-switch-track" />
          </label>
        </div>
      )}
    </>
  );
}

// Duration choices for the inline-wait select: fixed steps across the allowed
// 30-180 range (const.py MIN/MAX_CONFIRM_INLINE_WAIT_SECONDS), plus the access key's
// own value if the API set an off-step one (so it still displays correctly). 0
// (off) is rendered separately as the first option and is the DEFAULT (const.py
// DEFAULT_CONFIRM_INLINE_WAIT_SECONDS): a confirm-gated call returns pending
// immediately so approvals stage in the queue, and an agent that wants the
// outcome calls wait_for_approval. Turning the wait on makes a single action
// block, which is a preference rather than something every caller pays for.
function inlineWaitOptions(current: number): number[] {
  const base = [30, 45, 60, 90, 120, 150, 180];
  const withCurrent = current > 0 && !base.includes(current) ? [...base, current] : base;
  return [...new Set(withCurrent)].sort((a, b) => a - b);
}

// ---------------------------------------------------------------------------
// Access key settings presets (workspace model). A preset is a named snapshot of the
// access key's full settings; the ACTIVE preset absorbs live edits when the admin
// switches to another preset, and applying the active preset reverts to its
// saved state. Enforcement never reads presets; apply routes through the same
// backend paths as manual edits.
// ---------------------------------------------------------------------------

const MAX_PRESETS = 8; // mirrors const.py MAX_PRESETS_PER_ACCESS_KEY

// Normalized comparable view of a settings snapshot, shared by the access key's
// live state and a stored preset so dirty detection and diffs line up.
interface SettingsSnap {
  caps: Record<string, string>;
  pass_through: boolean;
  use_assist_exposure: boolean;
  announce_all_tools: boolean;
  confirm_inline_wait_seconds: number;
  rate_limit_requests: number;
  rate_limit_burst: number;
  permissions: import("../types").PermissionTree;
}

function snapOfAccessKey(tok: AccessKeyRecord): SettingsSnap {
  return {
    caps: Object.fromEntries(CAP_NAMES.map((c) => [c, tok[c]])),
    pass_through: tok.pass_through,
    use_assist_exposure: tok.pass_through ? (tok.use_assist_exposure ?? false) : false,
    announce_all_tools: tok.announce_all_tools ?? false,
    confirm_inline_wait_seconds: tok.confirm_inline_wait_seconds ?? 0,
    rate_limit_requests: tok.rate_limit_requests,
    rate_limit_burst: tok.rate_limit_burst,
    permissions: tok.permissions,
  };
}

function snapOfPreset(p: import("../types").AccessKeyPreset): SettingsSnap {
  return {
    caps: Object.fromEntries(CAP_NAMES.map((c) => [c, p.caps[c] ?? "deny"])),
    pass_through: p.pass_through,
    use_assist_exposure: p.pass_through ? p.use_assist_exposure : false,
    announce_all_tools: p.announce_all_tools,
    confirm_inline_wait_seconds: p.confirm_inline_wait_seconds ?? 0,
    rate_limit_requests: p.rate_limit_requests,
    rate_limit_burst: p.rate_limit_burst,
    permissions: p.permissions,
  };
}

function nodeSig(n?: import("../types").PermissionNode): string {
  return n ? `${n.state}|${n.hint ?? ""}` : "GREY|";
}

// Human-readable list of what changes going FROM one snapshot TO another.
// Empty means the two are identical (used as the dirty check).
function snapDiffLines(from: SettingsSnap, to: SettingsSnap): string[] {
  const lines: string[] = [];
  for (const c of CAP_NAMES) {
    if (from.caps[c] !== to.caps[c]) {
      lines.push(t("accessKeys.diffCapability", { capability: capLabel(c), from: capModeLabel(from.caps[c]), to: capModeLabel(to.caps[c]) }));
    }
  }
  if (from.pass_through !== to.pass_through) {
    lines.push(t("accessKeys.diffPassThrough", {
      from: from.pass_through ? t("accessKeys.on") : t("accessKeys.off"),
      to: to.pass_through ? t("accessKeys.on") : t("accessKeys.off"),
    }));
  }
  if (from.use_assist_exposure !== to.use_assist_exposure) {
    lines.push(t("accessKeys.diffAssistExposure", {
      from: from.use_assist_exposure ? t("accessKeys.on") : t("accessKeys.off"),
      to: to.use_assist_exposure ? t("accessKeys.on") : t("accessKeys.off"),
    }));
  }
  if (from.announce_all_tools !== to.announce_all_tools) {
    lines.push(t("accessKeys.diffAnnounceAll", {
      from: from.announce_all_tools ? t("accessKeys.on") : t("accessKeys.off"),
      to: to.announce_all_tools ? t("accessKeys.on") : t("accessKeys.off"),
    }));
  }
  if (from.confirm_inline_wait_seconds !== to.confirm_inline_wait_seconds) {
    lines.push(t("accessKeys.diffInlineWait", {
      from: from.confirm_inline_wait_seconds
        ? t("accessKeys.secondsShort", { n: from.confirm_inline_wait_seconds })
        : t("accessKeys.off"),
      to: to.confirm_inline_wait_seconds
        ? t("accessKeys.secondsShort", { n: to.confirm_inline_wait_seconds })
        : t("accessKeys.off"),
    }));
  }
  if (from.rate_limit_requests !== to.rate_limit_requests || from.rate_limit_burst !== to.rate_limit_burst) {
    lines.push(t("accessKeys.diffRateLimit", {
      fromRequests: from.rate_limit_requests,
      fromBurst: from.rate_limit_burst,
      toRequests: to.rate_limit_requests,
      toBurst: to.rate_limit_burst,
    }));
  }
  let permDiff = 0;
  for (const level of ["domains", "devices", "entities"] as const) {
    const keys = new Set([...Object.keys(from.permissions[level]), ...Object.keys(to.permissions[level])]);
    for (const k of keys) {
      if (nodeSig(from.permissions[level][k]) !== nodeSig(to.permissions[level][k])) permDiff++;
    }
  }
  if (permDiff > 0) lines.push(tn("accessKeys.diffPermissionTree", permDiff));
  return lines;
}

// Inline-editable preset name: same onblur-save pattern as EditableAccessKeyName.
function EditablePresetName(
  { accessKeyId, preset, onUpdate }:
  { accessKeyId: string; preset: import("../types").AccessKeyPreset; onUpdate: (t: AccessKeyRecord) => void },
) {
  const [value, setValue] = useState(preset.name);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => { setValue(preset.name); setErr(null); }, [preset.name]);

  async function commit() {
    const next = value.trim();
    if (next === preset.name) { setValue(preset.name); setErr(null); return; }
    if (!next || next.length > 40) {
      setErr(t("accessKeys.presetNameError"));
      setValue(preset.name);
      return;
    }
    setSaving(true);
    setErr(null);
    try {
      onUpdate(await api.renamePreset(accessKeyId, preset.id, next));
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t("accessKeys.renameFailed"));
      setValue(preset.name);
    } finally {
      setSaving(false);
    }
  }

  return (
    <span className="preset-name-edit" data-guide="window.presets#rename-delete">
      <BusyInput
        className="preset-name-input"
        data-help="help.presetName"
        value={value}
        busy={saving}
        spellCheck={false}
        maxLength={40}
        aria-label={t("accessKeys.presetNameAria", { name: preset.name })}
        title={t("accessKeys.presetRenameTitle")}
        onChange={(e) => setValue(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (isImeKey(e)) return;
          if (e.key === "Enter") { e.preventDefault(); (e.target as HTMLInputElement).blur(); }
          else if (e.key === "Escape") { setValue(preset.name); setErr(null); (e.target as HTMLInputElement).blur(); }
        }}
      />
      {err && <span className="access-key-name-error" role="alert">{err}</span>}
    </span>
  );
}

type PresetAction = { kind: "switch" | "revert" | "delete"; preset: import("../types").AccessKeyPreset };

function PresetsCard({ accessKey, onUpdate }: { accessKey: AccessKeyRecord; onUpdate: (t: AccessKeyRecord) => void }) {
  const [action, setAction] = useState<PresetAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [newName, setNewName] = useState("");

  const active = accessKey.presets.find((p) => p.id === accessKey.active_preset_id) ?? null;
  const liveSnap = snapOfAccessKey(accessKey);
  // Unsaved changes on the active preset: what a switch would save back into it,
  // and what a revert would discard.
  const dirtyLines = active ? snapDiffLines(snapOfPreset(active), liveSnap) : [];
  const dirty = dirtyLines.length > 0;

  async function runAction() {
    if (!action) return;
    setBusy(true);
    setError(null);
    try {
      if (action.kind === "delete") {
        onUpdate(await api.deletePreset(accessKey.id, action.preset.id));
      } else {
        const needsPtConfirm = action.preset.pass_through && !accessKey.pass_through;
        onUpdate(await api.applyPreset(accessKey.id, action.preset.id, needsPtConfirm));
      }
      setAction(null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.presetActionFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function createPreset() {
    const name = newName.trim();
    if (!name) return;
    setBusy(true);
    setError(null);
    try {
      onUpdate(await api.createPreset(accessKey.id, name));
      setNewName("");
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.presetCreateFailed"));
    } finally {
      setBusy(false);
    }
  }

  const needsPtConfirm = action != null && action.kind !== "delete"
    && action.preset.pass_through && !accessKey.pass_through;
  const applyLines = action && action.kind !== "delete"
    ? snapDiffLines(liveSnap, snapOfPreset(action.preset))
    : [];

  const cancel = () => { setAction(null); setError(null); };
  // The confirmation opens under the row of the preset it acts on.
  const confirmTitle = !action ? "" : action.kind === "switch" ? t("accessKeys.presetSwitchTitle", { name: action.preset.name })
    : action.kind === "revert" ? t("accessKeys.presetRevertTitle", { name: action.preset.name })
    : t("accessKeys.presetDeleteTitle", { name: action.preset.name });
  const confirmation = action && (
    <InlineConfirm
      key={`${action.kind}:${action.preset.id}`}
      label={confirmTitle}
      help={t(action.kind === "switch" ? "help.presetSwitchTo" : action.kind === "revert" ? "help.presetRevert" : "help.presetDelete")}
      tone={action.kind === "delete" ? "danger" : "warning"}
      acknowledge={needsPtConfirm ? t("accessKeys.presetPtUnderstand") : undefined}
      confirmLabel={action.kind === "switch" ? t("accessKeys.presetSwitch") : action.kind === "revert" ? t("accessKeys.presetRevert") : t("accessKeys.delete")}
      confirmIcon={action.kind === "delete" ? "delete" : "check"}
      confirmClassName={`btn btn-sm ${action.kind === "delete" ? "btn-danger" : action.kind === "revert" ? "btn-warning" : "btn-primary"}`}
      cancelLabel={t("accessKeys.cancel")}
      busy={busy}
      error={error}
      onConfirm={runAction}
      onCancel={cancel}
    >
      {action.kind === "switch" && (
        <>
          {dirty && active && (
            <div className="preset-confirm-section">
              <p>{tRich("accessKeys.presetSwitchSaveInto", { strong: (c) => <strong>{c}</strong> }, { name: active.name })}</p>
              <ul className="preset-diff-list">{dirtyLines.map((l) => <li key={l}>{l}</li>)}</ul>
            </div>
          )}
          <div className="preset-confirm-section">
            {applyLines.length > 0
              ? (
                <>
                  <p>{tRich("accessKeys.presetApplying", { strong: (c) => <strong>{c}</strong> }, { name: action.preset.name })}</p>
                  <ul className="preset-diff-list">{applyLines.map((l) => <li key={l}>{l}</li>)}</ul>
                </>
              )
              : <p>{t("accessKeys.presetNoChange")}</p>}
          </div>
        </>
      )}
      {action.kind === "revert" && (
        <div className="preset-confirm-section">
          <p>{tRich("accessKeys.presetRevertBody", { strong: (c) => <strong>{c}</strong> }, { name: action.preset.name })}</p>
          <ul className="preset-diff-list">{dirtyLines.map((l) => <li key={l}>{l}</li>)}</ul>
        </div>
      )}
      {action.kind === "delete" && (
        <p>{tRich("accessKeys.presetDeleteBody", { strong: (c) => <strong>{c}</strong> }, { name: action.preset.name })}</p>
      )}
      {needsPtConfirm && <p>{tRich("accessKeys.presetPtWarning", { strong: (c) => <strong>{c}</strong> })}</p>}
    </InlineConfirm>
  );

  // How switching and reverting work is in Help.
  return (
    <div className="preset-list" data-help="accessKeys.presetHint">
      {accessKey.presets.map((p) => {
        const isActive = p.id === accessKey.active_preset_id;
        return (
          <Fragment key={p.id}>
          <div className={`preset-row${isActive ? " preset-row-active" : ""}`}>
            <EditablePresetName accessKeyId={accessKey.id} preset={p} onUpdate={onUpdate} />
            {isActive && <span className="phx-outcome preset-state-active"><Icon name="success" size={14} />{t("accessKeys.presetActive")}</span>}
            {isActive && dirty && (
              <span className="phx-outcome preset-state-modified" data-help="accessKeys.presetModifiedTitle">
                <Icon name="change" size={14} />{t("accessKeys.presetModified")}
              </span>
            )}
            <span className="preset-row-actions">
              {!isActive && (
                <ActionButton icon="switchPreset" label={t("accessKeys.presetSwitchTo")} help="help.presetSwitchTo" guide="window.presets#switch-to" busy={busy} onClick={() => setAction({ kind: "switch", preset: p })} />
              )}
              {isActive && dirty && (
                <ActionButton icon="restoreVersion" label={t("accessKeys.presetRevertToSaved")} help="help.presetRevert" guide="window.presets#revert" busy={busy} onClick={() => setAction({ kind: "revert", preset: p })} />
              )}
              {!isActive && (
                <ActionButton icon="delete" label={t("accessKeys.delete")} name={t("accessKeys.presetDeleteAria", { name: p.name })} help="help.presetDelete" guide="window.presets#rename-delete" busy={busy}
                  onClick={() => setAction({ kind: "delete", preset: p })} />
              )}
            </span>
          </div>
          {action?.preset.id === p.id && confirmation}
          </Fragment>
        );
      })}
      {accessKey.presets.length === 0 && (
        <p className="preset-empty">{t("accessKeys.presetEmpty")}</p>
      )}

      <div className="preset-create-row" data-guide="window.presets#save-current">
        <BusyInput
          className="input"
          data-help="help.presetNewName"
          placeholder={t("accessKeys.presetNewName")}
          value={newName}
          maxLength={40}
          busy={busy} disabled={accessKey.presets.length >= MAX_PRESETS}
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !isImeKey(e)) createPreset(); }}
          aria-label={t("accessKeys.presetNewName")}
        />
        <ActionButton icon="add" label={t("accessKeys.presetSaveCurrent")} help="help.presetSaveCurrent" busy={busy}
          disabled={!newName.trim() || accessKey.presets.length >= MAX_PRESETS} onClick={() => void createPreset()} />
      </div>
      {accessKey.presets.length >= MAX_PRESETS && (
        <small className="preset-hint">{t("accessKeys.presetMax", { max: MAX_PRESETS })}</small>
      )}
      {!action && error && <ErrorMsg msg={error} />}
    </div>
  );
}

// Inline-editable access key name, shown in the key list while renaming. It saves
// on blur (and on Enter), validating format client-side and letting the server
// reject a name that clashes with another access key. Escape cancels.
const ACCESS_KEY_NAME_RE = /^[A-Za-z0-9_-]{3,32}$/;

export function EditableAccessKeyName({ accessKey, onRenamed, onDone, onError }: {
  accessKey: AccessKeyRecord;
  onRenamed: (t: AccessKeyRecord) => void;
  /** Called when editing ends: saved, unchanged, cancelled or refused. */
  onDone?: () => void;
  /**
   * Where a refused name is said, when not in the field's own small line: the
   * key list shows it under the row, where it is not cut off.
   * Called with null once there is nothing to say.
   */
  onError?: (message: string | null) => void;
}) {
  const [value, setValue] = useState(accessKey.name);
  const [err, setErrState] = useState<string | null>(null);
  const reportError = useRef(onError);
  reportError.current = onError;
  const setErr = useCallback((message: string | null) => { setErrState(message); reportError.current?.(message); }, []);
  useEffect(() => () => reportError.current?.(null), []);
  const [saving, setSaving] = useState(false);
  const input = useRef<HTMLInputElement | null>(null);

  useEffect(() => { setValue(accessKey.name); setErr(null); }, [accessKey.name, setErr]);
  useEffect(() => { input.current?.focus(); input.current?.select(); }, []);

  async function commit() {
    const next = value.trim();
    if (next === accessKey.name) { setValue(accessKey.name); setErr(null); onDone?.(); return; }
    if (!ACCESS_KEY_NAME_RE.test(next)) {
      // Keep the field open with the refused name, so it can be corrected.
      setErr(t("accessKeys.nameRuleError"));
      return;
    }
    setSaving(true);
    setErr(null);
    try {
      const updated = await api.patchAccessKey(accessKey.id, { name: next });
      onRenamed(updated);
      onDone?.();
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : t("accessKeys.renameFailed"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <span className="access-key-name-edit" data-guide="window.accessKeys#rename" onClick={(e) => e.stopPropagation()}>
      <BusyInput
        ref={input}
        className="access-key-name-input"
        data-help="help.accessKeyRename"
        value={value}
        busy={saving}
        spellCheck={false}
        maxLength={32}
        aria-label={t("accessKeys.accessKeyNameAria")}
        aria-invalid={!!err}
        aria-describedby={err && onError ? "access-key-rename-error" : undefined}
        title={t("accessKeys.accessKeyRenameTitle")}
        onChange={(e) => setValue(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (isImeKey(e)) return;
          if (e.key === "Enter") { e.preventDefault(); void commit(); }
          else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setValue(accessKey.name); setErr(null); onDone?.(); }
        }}
      />
      {err && !onError && <span className="access-key-name-error" role="alert">{err}</span>}
    </span>
  );
}

// ---------------------------------------------------------------------------
// The selected access key, shared by the Access Keys workspace's windows. The
// key list sits at the top; selecting a key fills Persona, Capabilities, the
// Permissions tree, Permission Summary, Key Settings and Presets below it.
// ---------------------------------------------------------------------------

type Depth = "entity" | "device" | "domain";

export interface AccessKeyDetail {
  accessKeyId: string;
  accessKey: AccessKeyRecord | null;
  /** The key shown is the one selected before, kept on screen and inert while the selected one loads. */
  stale: boolean;
  loading: boolean;
  error: string | null;
  presetsEnabled: boolean;
  esphome: EsphomeAvailability | null;
  /** Apply an edit, raising the reconnect reminder when the announced tools change. */
  applyUpdate: (updated: AccessKeyRecord) => void;
  /** Apply an edit that never changes the announced tools (notes, rate limits). */
  setAccessKey: (updated: AccessKeyRecord) => void;
  reconnectNeeded: boolean;
  dismissReconnect: () => void;
  /** The key action awaiting confirmation, whether it is running, and why it last failed when it stays open. */
  action: { kind: AccessKeyAction; busy: boolean; error?: string } | null;
  openAction: (kind: AccessKeyAction) => void;
  /** Run the confirmed action. */
  runAction: () => void;
  /** Close the confirmation, unless its action is running. */
  cancelAction: () => void;
  /** Whether the key list shows this key's name as an editable field. */
  renaming: boolean;
  setRenaming: (on: boolean) => void;
  entityTree: EntityTreeData | null;
  mesaProfileEntities: Set<string>;
  mesaProfileDevices: Set<string>;
  mesaProfileDomains: Set<string>;
  openMesa: (key: string, scope?: LinkScope, label?: string) => void;
  selectedEntityId: string;
  selectedDepth: Depth;
  revealNonce: number;
  revealNode: (eid: string, depth?: Depth, opts?: { reveal?: boolean }) => void;
  collapseTreeKey: number;
  onPermissionsChange: (tree: PermissionTree) => void;
}

const AccessKeyDetailContext = createContext<AccessKeyDetail | null>(null);

/** The selected access key's shared state, or null while none is selected. */
export function useAccessKeyDetail(): AccessKeyDetail | null {
  return useContext(AccessKeyDetailContext);
}

interface ProviderProps {
  /** The selected access key, or null while none is selected. */
  accessKeyId: string | null;
  /** Clear the selection, after the key is revoked. */
  onDeselect: () => void;
  onRefresh?: () => void;
  /** Bring the Permissions tree into view, after a jump from elsewhere. */
  onReveal?: () => void;
  // settings.access_key_presets_enabled; the Presets window shows only while it is on.
  presetsEnabled?: boolean;
  // Which ESPHome surfaces exist on this system; null while settings are loading,
  // when the ESPHome controls simply show no note.
  esphomeIntegration?: boolean | null;
  esphomeBuilder?: boolean | null;
}

export function AccessKeyDetailProvider({ accessKeyId, children, ...rest }: ProviderProps & { children: ReactNode }) {
  const [value, setValue] = useState<AccessKeyDetail | null>(null);
  const current = accessKeyId && value?.accessKeyId === accessKeyId ? value : null;
  // While another key loads, its windows keep the key before on screen, inert, so nothing
  // collapses to a loading state and grows again.
  const [held, setHeld] = useState<AccessKeyDetail | null>(null);
  const loaded = current?.accessKey ? current : null;
  useLayoutEffect(() => { if (loaded) setHeld(loaded); else if (!accessKeyId) setHeld(null); }, [loaded, accessKeyId]);
  const waiting = !!accessKeyId && !loaded && (!current || current.loading);
  const shown = useMemo(() => (waiting && held ? { ...held, stale: true } : current), [waiting, held, current]);
  return (
    <AccessKeyDetailContext.Provider value={shown}>
      {children}
      {accessKeyId && <SelectedAccessKey key={accessKeyId} accessKeyId={accessKeyId} {...rest} seed={held} publish={setValue} />}
    </AccessKeyDetailContext.Provider>
  );
}

// Holds one access key's state and its confirmations. Keyed by the key's id, so
// selecting another key starts from fresh state and late replies for the old one
// are dropped. Memoized: it renders only when its own state changes, then
// publishes the result to the windows.
const SelectedAccessKey = memo(function SelectedAccessKey({
  accessKeyId, onDeselect, onRefresh, onReveal, presetsEnabled = false, esphomeIntegration = null, esphomeBuilder = null, seed, publish,
}: Omit<ProviderProps, "accessKeyId"> & {
  accessKeyId: string;
  /** The key shown before, whose entity tree and MESA profiles this one starts from until its own arrive. */
  seed: AccessKeyDetail | null;
  publish: (value: AccessKeyDetail | null) => void;
}) {
  const [accessKey, setAccessKey] = useState<AccessKeyRecord | null>(null);
  const [mesaProfileEntities, setMesaProfileEntities] = useState<Set<string>>(() => seed?.mesaProfileEntities ?? new Set());
  const [mesaProfileDevices, setMesaProfileDevices] = useState<Set<string>>(() => seed?.mesaProfileDevices ?? new Set());
  const [mesaProfileDomains, setMesaProfileDomains] = useState<Set<string>>(() => seed?.mesaProfileDomains ?? new Set());
  // The entity whose MESA profile is being edited inline, and the canonical tag
  // vocabulary the editor needs.
  const [mesaEdit, setMesaEdit] = useState<{ scope: LinkScope; key: string; label?: string; isNew: boolean } | null>(null);
  const [canonicalTags, setCanonicalTags] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // One destructive action at a time, by construction: a single state makes
  // "two confirmations open at once" unrepresentable, and a running action
  // cannot be replaced or dismissed.
  const [action, setAction] = useState<AccessKeyDetail["action"]>(null);
  const openAction = useCallback((kind: AccessKeyAction) => setAction((a) => (a?.busy ? a : { kind, busy: false })), []);
  const cancelAction = useCallback(() => setAction((a) => (a?.busy ? a : null)), []);
  const endAction = () => setAction(null);
  const [rotatedRawAccessKey, setRotatedRawAccessKey] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [entityTree, setEntityTree] = useState<EntityTreeData | null>(() => seed?.entityTree ?? null);
  // Set when a change alters the announced tool list, to remind the operator to
  // reconnect the agent. Only surfaced when the access key has actually been used.
  const [reconnectNeeded, setReconnectNeeded] = useState(false);
  const [selectedEntityId, setSelectedEntityId] = useState("");
  const [selectedDepth, setSelectedDepth] = useState<Depth>("entity");
  // Bumped on every reveal request so clicking the same row re-triggers the
  // tree expand/scroll (selecting the same id/depth alone is a no-op in React).
  const [revealNonce, setRevealNonce] = useState(0);
  // opts.reveal defaults true (a jump from elsewhere, e.g. the Permission Summary,
  // still brings the tree into view and scrolls/expands/flashes the target).
  // Editing a permission directly in the tree passes reveal: false: the row is
  // already on screen, so scrolling it to center only risks the page moving
  // mid-click and the next click landing on a different row.
  const revealNode = useCallback((eid: string, depth: Depth = "entity", opts?: { reveal?: boolean }) => {
    setSelectedEntityId(eid);
    setSelectedDepth(depth);
    if (opts?.reveal !== false) {
      setRevealNonce((n) => n + 1);
      onReveal?.();
    }
  }, [onReveal]);
  const [collapseTreeKey, setCollapseTreeKey] = useState(0);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getAccessKey(accessKeyId);
      setAccessKey(data);
    } catch (e: unknown) {
      // The remembered key is gone, deleted or purged elsewhere: nothing here can
      // be shown or corrected for it, so the windows go back to asking for a key.
      if ((e as { status?: number }).status === 404) {
        onDeselect();
        return;
      }
      setError(e instanceof Error ? e.message : t("accessKeys.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [accessKeyId, onDeselect]);

  useEffect(() => { load(); }, [load]);

  // setAccessKey wrapper for the config editors (persona, capabilities, tool
  // announcement, pass-through). If the change alters the announced tool list and
  // the access key has been used by a client, raise the reconnect reminder.
  const applyUpdate = useCallback((updated: AccessKeyRecord) => {
    setAccessKey((current) => {
      if (current && updated.last_used_at && toolGatingChanged(current, updated)) setReconnectNeeded(true);
      return updated;
    });
  }, []);

  useEffect(() => {
    api.getEntityTree().then((tree) => { rememberEntityTree(tree); setEntityTree(tree); }).catch(() => null);
  }, []);

  // Which entities already have a MESA profile, so the windows can show
  // "view" (MESA) vs "create" (+). Reloaded after the inline editor saves so a
  // newly created profile flips its "+" to "MESA" in place.
  const loadMesaProfiles = useCallback(() => {
    api.listMesaProfiles({ all: true })
      .then((r) => setMesaProfileEntities(new Set(r.profiles.map((p) => p.entity_id))))
      .catch(() => null);
    // The tree offers device and domain profiles too, so it needs to know which
    // of those already exist to show "MESA" rather than "+". Separate reads
    // because each scope is its own endpoint; a failure just leaves that scope
    // showing "+", which opens the editor and loads the real profile anyway.
    api.listMesaDevices()
      .then((r) => setMesaProfileDevices(new Set(r.devices.map((d) => d.device_id))))
      .catch(() => null);
    api.listMesaDomains()
      .then((r) => setMesaProfileDomains(new Set(r.domains.map((d) => d.domain))))
      .catch(() => null);
  }, []);
  useEffect(() => { loadMesaProfiles(); }, [loadMesaProfiles]);

  // The canonical MESA tag vocabulary powers the inline editor's tag autocomplete.
  useEffect(() => { api.getMesaVocabulary().then((v) => setCanonicalTags(v.canonical_tags)).catch(() => null); }, []);

  // Open the MESA profile editor over the workspace. isNew mirrors the +/MESA
  // affordance that was clicked, which is driven by the same set, so the editor
  // opens in the mode the operator just saw.
  const openMesa = useCallback((key: string, scope: LinkScope = "entity", label?: string) => {
    const known = scope === "device" ? mesaProfileDevices
      : scope === "domain" ? mesaProfileDomains
      : mesaProfileEntities;
    setMesaEdit({ scope, key, label, isNew: !known.has(key) });
  }, [mesaProfileEntities, mesaProfileDevices, mesaProfileDomains]);

  async function revoke() {
    try {
      await api.revokeAccessKey(accessKeyId);
      // Any open Agent Chat window (panel or floating) drops the revoked access key
      // from its own list and reselects/clears, instead of continuing to show
      // (and let the user submit against) an access key that no longer works.
      window.dispatchEvent(new CustomEvent("phx-access-keys-changed"));
      announceOAuthChange(accessKeyId);
      onDeselect();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.revokeFailed"));
      endAction();
    }
  }

  async function rotate() {
    try {
      const resp = await api.rotateAccessKey(accessKeyId);
      const { access_key: rawAccessKey, ...record } = resp;
      // The new record (its updated time) tells the OAuth section its sign-ins just ended;
      // the announcement tells every other OAuth view on the page.
      setAccessKey(record);
      announceOAuthChange(accessKeyId);
      setRotatedRawAccessKey(rawAccessKey);
      onRefresh?.();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.rotateFailed"));
    } finally {
      // Closed on success and on failure alike.
      endAction();
    }
  }

  async function clearPermissions() {
    try {
      const updatedTree = await api.setPermissions(accessKeyId, { domains: {}, devices: {}, entities: {} });
      setAccessKey((prev) => prev ? { ...prev, permissions: updatedTree } : prev);
      setCollapseTreeKey((k) => k + 1);
      endAction();
    } catch (e: unknown) {
      // Unlike the others, this confirmation stays open on failure, showing why,
      // so the operator can retry without reopening it.
      const error = e instanceof Error ? e.message : t("accessKeys.clearPermsFailed");
      setAction((a) => (a ? { ...a, busy: false, error } : a));
    }
  }

  async function enablePassThrough() {
    try {
      const body: PatchAccessKeyBody = { pass_through: true, confirm_pass_through: true };
      const updated = await api.patchAccessKey(accessKeyId, body);
      applyUpdate(updated);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.enablePtFailed"));
    } finally {
      endAction();
    }
  }

  // The handlers read this render's props; runAction stays stable for the windows.
  const handlers = useRef<Record<AccessKeyAction, () => Promise<void>>>(null!);
  handlers.current = { revoke, rotate, clearPerms: clearPermissions, passThrough: enablePassThrough };
  const actionRef = useRef(action);
  actionRef.current = action;
  const runAction = useCallback(() => {
    const a = actionRef.current;
    if (!a || a.busy) return;
    setAction({ kind: a.kind, busy: true });
    void handlers.current[a.kind]();
  }, []);

  const onPermissionsChange = useCallback((tree: PermissionTree) => {
    setAccessKey((current) => {
      if (current?.id !== accessKeyId) return current;
      const updated = { ...current, permissions: tree };
      if (current.last_used_at && toolGatingChanged(current, updated)) setReconnectNeeded(true);
      return updated;
    });
  }, [accessKeyId]);

  const value = useMemo<AccessKeyDetail>(() => ({
    accessKeyId,
    accessKey,
    stale: false,
    loading,
    error,
    presetsEnabled,
    esphome: esphomeIntegration === null || esphomeBuilder === null ? null : { integration: esphomeIntegration, builder: esphomeBuilder },
    applyUpdate,
    setAccessKey,
    reconnectNeeded,
    dismissReconnect: () => setReconnectNeeded(false),
    action,
    openAction,
    runAction,
    cancelAction,
    renaming,
    setRenaming,
    entityTree,
    mesaProfileEntities,
    mesaProfileDevices,
    mesaProfileDomains,
    openMesa,
    selectedEntityId,
    selectedDepth,
    revealNonce,
    revealNode,
    collapseTreeKey,
    onPermissionsChange,
  }), [accessKeyId, accessKey, loading, error, presetsEnabled, esphomeIntegration, esphomeBuilder, applyUpdate, reconnectNeeded, action, openAction,
    runAction, cancelAction, renaming, entityTree, mesaProfileEntities, mesaProfileDevices, mesaProfileDomains, openMesa, selectedEntityId, selectedDepth, revealNonce,
    revealNode, collapseTreeKey, onPermissionsChange]);

  useLayoutEffect(() => { publish(value); }, [publish, value]);
  useLayoutEffect(() => () => publish(null), [publish]);

  return (
    <>
      {rotatedRawAccessKey && accessKey && (
        <RotatedAccessKeyModal rawAccessKey={rotatedRawAccessKey} accessKeyName={accessKey.name} accessKeyId={accessKey.id} oauthEnabled={!!accessKey.oauth_enabled} onClose={() => setRotatedRawAccessKey(null)} />
      )}

      {mesaEdit && (
        <ProfileEditor
          scope={mesaEdit.scope}
          profileKey={mesaEdit.key}
          keyLabel={mesaEdit.label}
          isNew={mesaEdit.isNew}
          entityTree={entityTree}
          canonicalTags={canonicalTags}
          onClose={() => setMesaEdit(null)}
          onSaved={loadMesaProfiles}
          // The target is whichever row was clicked, so it is fixed rather than
          // picked. Without this the editor shows its combobox and validates the
          // pre-filled key against a picker source this view does not supply,
          // which rejects every device id as "no matching device". The in-context
          // injector locks for the same reason: the caller already knows the
          // target, so re-deriving it can only go wrong.
          lockedKey
        />
      )}
    </>
  );
});

// ---------------------------------------------------------------------------
// The windows. Each shows the selected key, or a prompt to select one.
// ---------------------------------------------------------------------------

/**
 * A window's content for one key: drawn afresh for each key, so drafts never carry over to
 * another, and inert while it shows the key before.
 */
function KeyPad({ k, className = "phx-window-pad", children }: { k: { detail: AccessKeyDetail; accessKey: AccessKeyRecord }; className?: string; children: ReactNode }) {
  return <div key={k.accessKey.id} className={className} inert={k.detail.stale} aria-busy={k.detail.stale || undefined}>{children}</div>;
}

/** The selected key once loaded; otherwise what to show instead. */
function useLoadedKey(): { detail: AccessKeyDetail; accessKey: AccessKeyRecord } | { placeholder: ReactNode } {
  const detail = useAccessKeyDetail();
  if (!detail) return { placeholder: <p className="phx-window-empty">{t("workspace.selectAccessKey")}</p> };
  if (detail.loading && !detail.accessKey) return { placeholder: <Loading /> };
  if (!detail.accessKey) return { placeholder: <ErrorMsg msg={detail.error ?? t("accessKeys.loadFailed")} /> };
  return { detail, accessKey: detail.accessKey };
}

/**
 * Rotate, Revoke or Enable Pass-Through awaiting confirmation, shown above the
 * key list. What each does reads in Help, for the box and its controls, not in
 * it; Rotate confirms in the same gold as Enable Pass-Through.
 */
const KEY_ACTION_GUIDE: Record<Exclude<AccessKeyAction, "clearPerms">, string> = {
  rotate: "window.accessKeys#rotate",
  revoke: "window.accessKeys#revoke",
  passThrough: "window.accessKeys#enable-pass-through",
};

/** How many apps an OAuth sign-in ends with this key's rotation or revocation; 0 when unknown. */
function useSignInCount(accessKey: AccessKeyRecord | null, asking: boolean): number {
  const [count, setCount] = useState(0);
  const id = accessKey?.id;
  const enabled = !!accessKey?.oauth_enabled;
  useEffect(() => {
    setCount(0);
    if (!asking || !id || !enabled) return;
    let live = true;
    api.getAccessKeyOAuth(id).then((s) => { if (live) setCount(s.sign_ins.length); }).catch(() => {});
    return () => { live = false; };
  }, [asking, id, enabled]);
  return count;
}

function KeyActionConfirmation({ detail }: { detail: AccessKeyDetail }) {
  const a = detail.action;
  const signIns = useSignInCount(detail.accessKey, a?.kind === "rotate" || a?.kind === "revoke");
  if (!a || a.kind === "clearPerms") return null;
  // The acknowledgement names the key, so the box says which key it acts on.
  const name = { name: detail.accessKey?.name ?? "" };
  const ack = (key: string) => ({ check: tRich(key, { code: (c) => <code>{c}</code> }, name), checkLabel: tPlain(key, name) });
  const text = a.kind === "rotate" ? {
    title: t("accessKeys.rotateAccessKeyTitle"), help: t("accessKeys.rotateBody"), ...ack("accessKeys.rotateCheck"),
    confirm: t("accessKeys.rotateAccessKeyTitle"), icon: "check" as const, className: "btn btn-warning btn-sm", tone: "warning" as const,
  } : a.kind === "revoke" ? {
    title: t("accessKeys.revokeAccessKeyTitle"), help: t("accessKeys.revokeBody"), ...ack("accessKeys.revokeCheck"),
    confirm: t("accessKeys.revokeAccessKeyTitle"), icon: "delete" as const, className: "btn btn-danger btn-sm", tone: "danger" as const,
  } : {
    title: t("accessKeys.enablePtTitle"), help: tPlain("accessKeys.enablePtBody"), ...ack("accessKeys.enablePtCheck"),
    confirm: t("accessKeys.enablePtLabel"), icon: "check" as const, className: "btn btn-warning btn-sm", tone: "warning" as const,
  };
  return (
    <div data-guide={KEY_ACTION_GUIDE[a.kind]}>
    <InlineConfirm key={a.kind} label={text.title} tone={text.tone} acknowledge={text.check} acknowledgeLabel={text.checkLabel} help={text.help}
      confirmLabel={text.confirm} confirmIcon={text.icon} confirmClassName={text.className}
      cancelLabel={t("accessKeys.cancel")} busy={a.busy} onConfirm={detail.runAction} onCancel={detail.cancelAction}>
      {a.kind !== "passThrough" && signIns > 0 ? <p>{tn("oauth.endsSignIns", signIns)}</p> : undefined}
    </InlineConfirm>
    </div>
  );
}

/**
 * Clear All Permissions awaiting confirmation, shown above the Permissions tree.
 * The toolbar's Clear All Permissions opens and closes it, so
 * a click on that tool is not a click elsewhere.
 */
function ClearPermissionsConfirmation({ detail }: { detail: AccessKeyDetail }) {
  const box = useRef<HTMLDivElement | null>(null);
  const tool = useMemo<RefObject<HTMLElement | null>>(() => ({
    get current() {
      const root = box.current?.getRootNode() as Document | ShadowRoot | undefined;
      return root?.querySelector<HTMLElement>('.phx-toolbar-button[data-tool="clearAll"]') ?? null;
    },
  }), []);
  const a = detail.action;
  if (a?.kind !== "clearPerms") return null;
  return (
    <div ref={box} data-guide="window.permissions#clear-all">
      <InlineConfirm label={t("workspace.clearAllPermissions")} title={t("accessKeys.clearPermsTitle")} help={t("help.clearAllPermissions")} tone="danger" confirmLabel={t("accessKeys.clearAll")}
        confirmIcon="clearPermissions" confirmClassName="btn btn-danger btn-sm" cancelLabel={t("accessKeys.cancel")} busy={a.busy} error={a.error}
        onConfirm={detail.runAction} onCancel={detail.cancelAction} opener={tool}>
        <p>{t("accessKeys.clearPermsBody")}</p>
      </InlineConfirm>
    </div>
  );
}

/**
 * Notices about the selected key, and its action awaiting confirmation, shown above the key list.
 * What a pass-through key may do is the Mode column's Help, not a banner here.
 */
export function AccessKeyNotices() {
  const detail = useAccessKeyDetail();
  const accessKey = detail?.accessKey;
  if (!detail || !accessKey) return null;
  return (
    <>
      {!detail.stale && <KeyActionConfirmation detail={detail} />}
      {!detail.stale && detail.error && <ErrorMsg msg={detail.error} />}
      <StatusRegion>{!detail.stale && detail.reconnectNeeded && (
        <div className="banner banner-info reconnect-banner" data-guide="window.accessKeys#reconnect">
          <span className="reconnect-banner-text">
            {tRich("accessKeys.reconnectBanner", { strong: (c) => <strong>{c}</strong> })}
          </span>
          <button
            className="reconnect-banner-dismiss"
            data-help="help.reconnectDismiss"
            onClick={detail.dismissReconnect}
            aria-label={t("accessKeys.reconnectDismiss")}
          >&times;</button>
        </div>
      )}</StatusRegion>
    </>
  );
}

/** Key Actions for the selected key, offered on the toolbar with the key list's tools. */
export function useKeyActionsTool(): ToolGroup | null {
  const detail = useAccessKeyDetail();
  const accessKey = detail?.accessKey;
  if (!detail || !accessKey) return null;
  // While the next key loads, the actions stay on the toolbar but do nothing.
  const menu = (): MenuEntry[] => [
    { id: "rename", label: t("workspace.rename"), help: t("help.keyRename"), onSelect: () => detail.setRenaming(true) },
    { id: "rotate", label: t("accessKeys.rotate"), help: t("help.keyRotate"), onSelect: () => detail.openAction("rotate") },
    { id: "passThrough", label: t("accessKeys.enablePtLabel"), help: t("help.keyEnablePassThrough"), disabled: accessKey.pass_through || accessKey.persona === "home_companion",
      hint: accessKey.persona === "home_companion" ? t("accessKeys.companionUnavailable") : undefined, onSelect: () => detail.openAction("passThrough") },
    "separator",
    { id: "revoke", label: t("accessKeys.revoke"), help: t("help.keyRevoke"), onSelect: () => detail.openAction("revoke") },
  ];
  return { id: "selectedKey", label: accessKey.name, tools: [{ id: "keyActions", label: t("workspace.keyActions"), icon: "keyActions", help: "help.keyActions", menu, disabled: detail.stale }] };
}

export function PersonaWindow() {
  const k = useLoadedKey();
  if ("placeholder" in k) return <>{k.placeholder}</>;
  return (
    <KeyPad k={k}>
      <PersonaPicker accessKey={k.accessKey} onUpdate={k.detail.applyUpdate} esphome={k.detail.esphome} />
    </KeyPad>
  );
}

export function CapabilitiesWindow() {
  const k = useLoadedKey();
  if ("placeholder" in k) return <>{k.placeholder}</>;
  return (
    <KeyPad k={k}>
      <CapabilityMatrix accessKey={k.accessKey} onUpdate={k.detail.applyUpdate} esphome={k.detail.esphome} />
    </KeyPad>
  );
}

type KeySettingsTab = "guidance" | "behavior" | "oauth";
const KEY_SETTINGS_TABS: readonly KeySettingsTab[] = ["guidance", "behavior", "oauth"];
const KEY_TAB_LABEL: Record<KeySettingsTab, string> = { guidance: "accessKeys.cardGuidance", behavior: "accessKeys.cardAgentBehavior", oauth: "accessKeys.tabOAuth" };
const KEY_TAB_HELP: Record<KeySettingsTab, string> = { guidance: "accessKeys.tabGuidanceHelp", behavior: "accessKeys.tabBehaviorHelp", oauth: "accessKeys.tabOAuthHelp" };
const KEY_TAB_GUIDE: Record<KeySettingsTab, string> = { guidance: "window.keySettings#guidance", behavior: "window.keySettings#agent-behavior", oauth: "window.keySettings#oauth-sign-in" };
/** The tab last shown, kept while another key is selected, as the Home Assistant settings keep theirs. */
let lastKeySettingsTab: KeySettingsTab = "guidance";

/**
 * The key's specialized settings on local tabs: Guidance for its agents; Agent Behavior
 * (tool announcement, the inline approval wait, Assist exposure for pass-through keys, and
 * rate limiting); and OAuth sign-in. Each tab keeps its state while another is shown.
 */
export function KeySettingsWindow() {
  const k = useLoadedKey();
  const [current, setCurrent] = useState<KeySettingsTab>(lastKeySettingsTab);
  // The window can be open in two workspaces at once, so each keeps ids of its own.
  const uid = useId();
  const keyTabId = (tab: KeySettingsTab) => `phx-key-tab-${tab}-${uid}`;
  const keyPanelId = (tab: KeySettingsTab) => `phx-key-panel-${tab}-${uid}`;
  const rateId = `phx-key-rate-${uid}`;
  if ("placeholder" in k) return <>{k.placeholder}</>;
  const choose = (tab: KeySettingsTab) => { lastKeySettingsTab = tab; setCurrent(tab); };
  const onKeyDown = (e: ReactKeyboardEvent<HTMLButtonElement>) => {
    const at = KEY_SETTINGS_TABS.indexOf(current);
    const last = KEY_SETTINGS_TABS.length - 1;
    const next = e.key === "ArrowRight" ? KEY_SETTINGS_TABS[(at + 1) % KEY_SETTINGS_TABS.length]
      : e.key === "ArrowLeft" ? KEY_SETTINGS_TABS[(at + last) % KEY_SETTINGS_TABS.length]
        : e.key === "Home" ? KEY_SETTINGS_TABS[0] : e.key === "End" ? KEY_SETTINGS_TABS[last] : null;
    if (!next) return;
    e.preventDefault();
    choose(next);
    (e.currentTarget.parentElement?.querySelector(`[id="${keyTabId(next)}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <KeyPad k={k} className="phx-window-pad phx-key-settings">
      <div className="phx-local-tabs" role="tablist" aria-label={t("workspace.keySettings")}>
        {KEY_SETTINGS_TABS.map((tab) => (
          <button key={tab} id={keyTabId(tab)} type="button" role="tab" className="phx-local-tab" aria-selected={tab === current}
            data-guide={KEY_TAB_GUIDE[tab]} data-help={KEY_TAB_HELP[tab]} aria-controls={keyPanelId(tab)}
            tabIndex={tab === current ? 0 : -1} onClick={() => choose(tab)} onKeyDown={onKeyDown}>
            {t(KEY_TAB_LABEL[tab])}
          </button>
        ))}
      </div>
      <div id={keyPanelId("guidance")} role="tabpanel" aria-labelledby={keyTabId("guidance")} hidden={current !== "guidance"}
        className="phx-key-settings-panel" data-guide="window.keySettings#guidance">
        <AccessKeyNotes accessKey={k.accessKey} onUpdate={k.detail.setAccessKey} />
      </div>
      <div id={keyPanelId("behavior")} role="tabpanel" aria-labelledby={keyTabId("behavior")} hidden={current !== "behavior"}
        className="phx-key-settings-panel" data-guide="window.keySettings#agent-behavior">
        <ToolAnnouncementToggle accessKey={k.accessKey} onUpdate={k.detail.applyUpdate} />
        <section className="phx-key-settings-section" aria-labelledby={rateId} data-guide="window.keySettings#rate-limiting">
          <h3 id={rateId} className="phx-section-title">{t("accessKeys.cardRateLimiting")}</h3>
          <RateLimitConfig accessKey={k.accessKey} onUpdate={k.detail.setAccessKey} />
        </section>
      </div>
      <div id={keyPanelId("oauth")} role="tabpanel" aria-labelledby={keyTabId("oauth")} hidden={current !== "oauth"}
        className="phx-key-settings-panel" data-guide="window.keySettings#oauth-sign-in">
        <AccessKeyOAuth accessKeyId={k.accessKey.id} version={k.accessKey.updated_at} onUpdate={k.detail.setAccessKey} />
      </div>
    </KeyPad>
  );
}

export function PresetsWindow() {
  const k = useLoadedKey();
  if ("placeholder" in k) return <>{k.placeholder}</>;
  return (
    <KeyPad k={k}>
      <PresetsCard accessKey={k.accessKey} onUpdate={k.detail.applyUpdate} />
    </KeyPad>
  );
}

export function PermissionsWindow() {
  const k = useLoadedKey();
  const detail = "detail" in k ? k.detail : null;
  const scoped = "accessKey" in k && !k.accessKey.pass_through;
  // Clear All acts on the whole tree, so it sits on the toolbar while the tree is shown.
  // Select By only narrows what the tree shows, so it sits beside the tree's own filter.
  const onToolbar = useToolbarTools(detail && scoped ? [{
    id: "permissions",
    label: t("accessKeys.permissionsTree"),
    tools: [
      // Clearing is not deleting, and like the other destructive buttons it turns red only to confirm.
      { id: "clearAll", label: t("workspace.clearAllPermissions"), icon: "clearPermissions", help: "help.clearAllPermissions", disabled: detail.stale,
        pressed: detail.action?.kind === "clearPerms",
        onSelect: () => (detail.action?.kind === "clearPerms" ? detail.cancelAction() : detail.openAction("clearPerms")) },
    ],
  }] : []);
  const companion = useCompanionDomains(!("placeholder" in k) && k.accessKey.persona === "home_companion");
  if ("placeholder" in k) return <>{k.placeholder}</>;
  const { accessKey } = k;
  if (accessKey.pass_through) {
    return <KeyPad k={k}><div data-guide="window.permissions#pass-through"><PassThroughNotice accessKey={accessKey} onUpdate={k.detail.applyUpdate} /></div></KeyPad>;
  }
  return (
    <KeyPad k={k}>
      {!onToolbar && k.detail.action?.kind !== "clearPerms" && (
        <div className="tree-header-actions">
          <ActionButton icon="clearPermissions" label={t("accessKeys.clearAll")} help="help.clearAllPermissions" className="btn btn-outline btn-sm" guide="window.permissions#clear-all" onClick={() => k.detail.openAction("clearPerms")} />
        </div>
      )}
      <ClearPermissionsConfirmation detail={k.detail} />
      <EntityTree
        accessKeyId={accessKey.id}
        selectBy
        permissions={accessKey.permissions}
        onPermissionsChange={k.detail.onPermissionsChange}
        onEntityClick={k.detail.revealNode}
        collapseKey={k.detail.collapseTreeKey}
        revealEntity={k.detail.selectedEntityId || undefined}
        revealDepth={k.detail.selectedDepth}
        revealNonce={k.detail.revealNonce}
        mesaProfileEntities={k.detail.mesaProfileEntities}
        mesaProfileDevices={k.detail.mesaProfileDevices}
        mesaProfileDomains={k.detail.mesaProfileDomains}
        onOpenMesa={k.detail.openMesa}
        companion={companion}
      />
    </KeyPad>
  );
}

export function PermissionSummaryWindow() {
  const k = useLoadedKey();
  const companion = useCompanionDomains(!("placeholder" in k) && k.accessKey.persona === "home_companion");
  if ("placeholder" in k) return <>{k.placeholder}</>;
  if (k.accessKey.pass_through) return <p className="phx-window-empty">{t("workspace.summaryPassThrough")}</p>;
  return (
    <KeyPad k={k}>
      <div data-guide="window.permissionSummary#summary-table">
      <PermissionSummary
        permissions={k.accessKey.permissions}
        entityTree={k.detail.entityTree}
        onEntityClick={k.detail.revealNode}
        mesaProfileEntities={k.detail.mesaProfileEntities}
        onOpenMesa={k.detail.openMesa}
        companion={companion}
      />
      </div>
    </KeyPad>
  );
}
