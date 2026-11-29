/**
 * Creating an access key: the form shown in place at the top of the Access Keys
 * window, then a dialog with the new key's one-time secret and the ways to use
 * it. The secret stays in a dialog so it cannot be scrolled past or lost by
 * moving a window.
 */

import React, { useEffect, useId, useMemo, useRef, useState, type RefObject } from "react";
import type { AccessKeyRecord, CreateAccessKeyBody } from "../types";
import { api } from "../api";
import { t } from "../i18n";
import { tRich } from "../i18n/rich";
import { Modal, ModalHeader } from "./Modal";
import { ConnectInstructions, CopyCodeBox } from "./ConnectInstructions";
import { ActionButton } from "../ui/ActionButton";
import { Icon, type IconName } from "../ui/Icon";
import { useClickAway } from "../ui/useClickAway";
import { helpRow } from "../ui/SettingLabel";
import { isImeKey } from "../utils/ime";
import { NumberField } from "../ui/NumberField";

const NAME_REGEX = /^[A-Za-z0-9_\-]{3,32}$/;

interface Props {
  existingNames: string[];
  onCreated: (accessKey: AccessKeyRecord, rawAccessKey: string) => void;
  onClose: () => void;
  onOpenSettings: () => void;
  /** Told whether a key is being created or its one-time secret is shown, when closing the form would lose it. */
  onBusyChange?: (busy: boolean) => void;
}

type TtlUnit = "minutes" | "hours" | "days" | "weeks" | "none";

function slugify(name: string) {
  return name.toLowerCase().replace(/-/g, "_");
}

function addMinutes(m: number): string {
  const d = new Date(Date.now() + m * 60000);
  return d.toISOString();
}


// The raw-access-key reveal block (amber warning + monospace access key). Shared by the
// post-create modal and the onboarding wizard so both look identical. The
// warning text is overridable because the wizard shows the access key again on its
// Connect step, so the default "will not be shown again" copy is inaccurate there.
export function RawAccessKeyDisplay({ rawAccessKey, note }: { rawAccessKey: string; note?: React.ReactNode }) {
  return (
    <>
      <div className="amber-block">
        {note ?? <p>{tRich("accessKeys.rawAccessKeyNote", { strong: (c) => <strong>{c}</strong> })}</p>}
      </div>
      <CopyCodeBox title={t("wizard.accessKeyLabel")} value={rawAccessKey} />
    </>
  );
}

interface PostCreateProps {
  rawAccessKey: string;
  accessKeyName: string;
  accessKeyId: string;
  oauthEnabled: boolean;
  onOpenSettings: () => void;   // "Use This Access Key in Home Assistant" closes this dialog and opens Settings
  onDone: () => void;           // finish -> refresh + open the new access key's detail page
}

// After an access key is created, offer three ways forward instead of dumping the raw
// access key immediately: connect an external agent, set up in-panel Agent Chat, or
// just reveal the access key to copy. It is drawn over the whole workspace, not inside
// the Access Keys window, with plain rows and icons, no coloured accents.
function PostCreateModal({ rawAccessKey, accessKeyName, accessKeyId, oauthEnabled, onOpenSettings, onDone }: PostCreateProps) {
  const [view, setView] = useState<"choice" | "connect" | "access-key">("choice");

  // On view switches the clicked control unmounts; refocus the first control
  // of the new view so keyboard focus never falls out of the dialog.
  const viewsRef = useRef<HTMLDivElement>(null);
  const prevViewRef = useRef(view);
  useEffect(() => {
    if (prevViewRef.current === view) return;
    prevViewRef.current = view;
    viewsRef.current
      ?.querySelector<HTMLElement>("button, [href], input, select, textarea")
      ?.focus();
  }, [view]);

  const choices: { id: string; icon: IconName; title: string; sub: string; onClick: () => void }[] = [
    { id: "connect", icon: "popOut", title: t("accessKeys.postCreateConnectTitle"), sub: t("accessKeys.postCreateConnectSub"), onClick: () => setView("connect") },
    { id: "chat", icon: "agentChat", title: t("accessKeys.postCreateChatTitle"), sub: t("accessKeys.postCreateChatSub"), onClick: onOpenSettings },
    { id: "show", icon: "accessKeys", title: t("accessKeys.postCreateShowTitle"), sub: t("accessKeys.postCreateShowSub"), onClick: () => setView("access-key") },
  ];
  const back = <ActionButton icon="back" label={t("accessKeys.back")} className="btn btn-ghost btn-sm" onClick={() => setView("choice")} />;
  const done = <ActionButton icon="check" label={t("accessKeys.done")} className="btn btn-primary btn-sm" onClick={onDone} />;

  return (
    <Modal titleId="created-access-key-title" onClose={onDone} overWorkspace dismiss="escape">
      <ModalHeader id="created-access-key-title" title={t("accessKeys.accessKeyCreatedTitle", { name: accessKeyName })}
        closeLabel={t("common.close")} onClose={onDone} />
      <div ref={viewsRef} style={{ display: "contents" }}>

      {view === "choice" && (
        <>
          <p className="modal-body-text">{t("accessKeys.postCreateQuestion")}</p>
          <div className="post-create-choices">
            {choices.map((c) => (
              <button key={c.id} type="button" className="post-create-choice" onClick={c.onClick} aria-label={c.title} aria-description={c.sub}>
                <Icon name={c.icon} size={18} className="post-create-choice-icon" />
                <span className="post-create-choice-text">
                  <span className="post-create-choice-title">{c.title}</span>
                  <span className="post-create-choice-sub">{c.sub}</span>
                </span>
              </button>
            ))}
          </div>
          <div className="modal-actions">
            <ActionButton icon="close" label={t("common.close")} className="btn btn-outline btn-sm" onClick={onDone} />
          </div>
        </>
      )}

      {view === "connect" && (
        <>
          <ConnectInstructions accessKey={rawAccessKey} accessKeyName={accessKeyName} accessKeyId={accessKeyId} oauthEnabled={oauthEnabled} />
          <div className="modal-actions">{back}{done}</div>
        </>
      )}

      {view === "access-key" && (
        <>
          <RawAccessKeyDisplay rawAccessKey={rawAccessKey} />
          <p className="modal-body-text">{t("accessKeys.postCreateReplaceNote")}</p>
          <div className="modal-actions">{back}{done}</div>
        </>
      )}
      </div>
    </Modal>
  );
}

export function AccessKeyCreateForm({ existingNames, onCreated, onClose, onOpenSettings, onBusyChange }: Props) {
  const [name, setName] = useState("");
  const [ttlUnit, setTtlUnit] = useState<TtlUnit>("none");
  const [ttlValue, setTtlValue] = useState("24");
  const [passThrough, setPassThrough] = useState(false);
  const [ptConfirmed, setPtConfirmed] = useState(false);
  const [oauthEnabled, setOauthEnabled] = useState(false);
  const [rateLimitRequests, setRateLimitRequests] = useState("60");
  const [rateLimitBurst, setRateLimitBurst] = useState("10");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdAccessKey, setCreatedAccessKey] = useState<{ record: AccessKeyRecord; raw: string } | null>(null);
  // A click anywhere else dismisses the form, as other forms in Phoenix do; never
  // while the key is being created. It waits for the click, so the row below the form still gets it,
  // and the toolbar's Create Access Key, which opened it, leaves it open.
  const form = useRef<HTMLElement | null>(null);
  const createTool = useMemo<RefObject<HTMLElement | null>>(() => ({
    get current() {
      const root = form.current?.getRootNode() as Document | ShadowRoot | undefined;
      return root?.querySelector<HTMLElement>('.phx-toolbar-button[data-tool="create"]') ?? null;
    },
  }), []);
  useClickAway(form, onClose, !saving && !createdAccessKey, createTool, "click");
  // Whether closing the form now would lose a key being created or its one-time secret.
  const busy = saving || !!createdAccessKey;
  useEffect(() => { onBusyChange?.(busy); }, [busy, onBusyChange]);
  useEffect(() => () => onBusyChange?.(false), [onBusyChange]);

  const nameError = (() => {
    if (!name) return null;
    if (!NAME_REGEX.test(name)) return t("accessKeys.nameFormatError");
    const slug = slugify(name);
    if (existingNames.some((n) => slugify(n) === slug)) return t("accessKeys.nameDuplicateError");
    return null;
  })();
  // A name being typed is too short at first: its error waits until the name could be complete or
  // the field is left, so a screen reader does not interrupt the first keystroke with it.
  const [nameLeft, setNameLeft] = useState(false);
  const shownNameError = nameError && (nameLeft || name.length >= 3) ? nameError : null;
  const uid = useId();

  const reqNum = parseInt(rateLimitRequests, 10);
  const burstDisabled = isNaN(reqNum) || reqNum === 0;

  // A key must expire in the future: an empty, zero or negative amount would
  // create one that is already expired.
  const ttlAmount = Number(ttlValue);
  const ttlInvalid = ttlUnit !== "none" && !(ttlValue.trim() !== "" && Number.isInteger(ttlAmount) && ttlAmount >= 1);

  const canSubmit =
    name.length >= 3 &&
    !nameError &&
    !ttlInvalid &&
    (!passThrough || ptConfirmed);

  async function submit() {
    setSaving(true);
    setError(null);
    try {
      let expiresAt: string | undefined;
      if (ttlUnit !== "none") {
        const n = parseInt(ttlValue, 10);
        const minutes =
          ttlUnit === "minutes" ? n :
          ttlUnit === "hours" ? n * 60 :
          ttlUnit === "days" ? n * 60 * 24 :
          n * 60 * 24 * 7;
        expiresAt = addMinutes(minutes);
      }
      const burstNum = burstDisabled ? 0 : parseInt(rateLimitBurst, 10);
      const body: CreateAccessKeyBody = {
        name,
        expires_at: expiresAt,
        pass_through: passThrough,
        confirm_pass_through: passThrough ? true : undefined,
        rate_limit_requests: parseInt(rateLimitRequests, 10) || 0,
        rate_limit_burst: burstNum,
        oauth_enabled: oauthEnabled || undefined,
      };
      const resp = await api.createAccessKey(body);
      const { access_key: rawAccessKey, ...record } = resp;
      setCreatedAccessKey({ record, raw: rawAccessKey });
      // The caller's onRefresh covers the panel shell, but the floating chat
      // window is a separate bundle that only learns about new access keys here.
      window.dispatchEvent(new CustomEvent("phx-access-keys-changed"));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("accessKeys.createFailed"));
    } finally {
      setSaving(false);
    }
  }

  if (createdAccessKey) {
    return (
      <PostCreateModal
        rawAccessKey={createdAccessKey.raw}
        accessKeyName={createdAccessKey.record.name}
        accessKeyId={createdAccessKey.record.id}
        oauthEnabled={!!createdAccessKey.record.oauth_enabled}
        onOpenSettings={() => { onClose(); onOpenSettings(); }}
        onDone={() => {
          onCreated(createdAccessKey.record, createdAccessKey.raw);
          onClose();
        }}
      />
    );
  }

  return (
    <section ref={form} className="phx-inline-form" aria-labelledby={`${uid}title`} data-guide="window.accessKeys#create-key"
      onKeyDown={(e) => {
        if (e.key !== "Escape" || saving || isImeKey(e)) return;
        e.preventDefault();
        e.stopPropagation();
        onClose();
      }}>
      <h3 className="phx-section-title" id={`${uid}title`}>{t("accessKeys.createAccessKey")}</h3>

      {/* Two columns of fields: name and expiry, then the rate limits; one column in a narrow window. */}
      <div className="access-key-create-fields">
        <div className="field access-key-create-name" data-guide="window.accessKeys#key-name">
          <label htmlFor={`${uid}name`}>{t("accessKeys.nameLabel")}</label>
          <input
            id={`${uid}name`}
            data-help="help.accessKeyName"
            className={`input${shownNameError ? " error" : ""}`}
            value={name}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => setNameLeft(true)}
            placeholder={t("accessKeys.namePlaceholder")}
            maxLength={32}
            autoFocus
            aria-invalid={shownNameError ? true : undefined}
            aria-describedby={shownNameError ? `${uid}name-error` : undefined}
          />
          {shownNameError && <span className="field-error" id={`${uid}name-error`} role="alert">{shownNameError}</span>}
        </div>

        <div className="field">
          <label htmlFor={`${uid}expiry`} data-guide="window.accessKeys#key-expiry">{t("accessKeys.expiryLabel")}</label>
          <div className="access-key-create-expiry-row" data-guide="window.accessKeys#key-expiry">
            <select
              id={`${uid}expiry`}
              data-help="help.keyExpiry"
              className="input input-auto"
              value={ttlUnit}
              onChange={(e) => setTtlUnit(e.target.value as TtlUnit)}
            >
              <option value="none">{t("accessKeys.expiryNone")}</option>
              <option value="minutes">{t("accessKeys.expiryMinutes")}</option>
              <option value="hours">{t("accessKeys.expiryHours")}</option>
              <option value="days">{t("accessKeys.expiryDays")}</option>
              <option value="weeks">{t("accessKeys.expiryWeeks")}</option>
            </select>
            {ttlUnit !== "none" && (
              <NumberField
                aria-label={t("accessKeys.expiryAmountAria")}
                data-help="help.keyExpiry"
                className="input access-key-create-expiry-value"
                min={1}
                value={ttlValue}
                aria-invalid={ttlInvalid}
                aria-describedby={ttlInvalid ? `${uid}expiry-error` : undefined}
                onChange={(e) => setTtlValue(e.target.value)}
              />
            )}
          </div>
          {ttlInvalid && <span id={`${uid}expiry-error`} className="field-error" role="alert">{t("accessKeys.expiryAmountError")}</span>}
        </div>

        {!passThrough && (
          <>
            <div className="field access-key-create-number" data-guide="window.accessKeys#key-rate-limits" {...helpRow(t("help.createRateLimits"))}>
              <label htmlFor={`${uid}requests`}>{t("accessKeys.rateRequestsShort")}</label>
              <NumberField
                id={`${uid}requests`}
                className="input"
                min={0}
                value={rateLimitRequests}
                aria-describedby={`${uid}rate-hint`}
                onChange={(e) => setRateLimitRequests(e.target.value)}
              />
            </div>
            <div className="field access-key-create-number" data-guide="window.accessKeys#key-rate-limits" {...helpRow(t("help.createRateLimits"))}>
              <label htmlFor={`${uid}burst`}>{t("accessKeys.rateBurstShort")}</label>
              <NumberField
                id={`${uid}burst`}
                className="input"
                min={0}
                value={burstDisabled ? "0" : rateLimitBurst}
                disabled={burstDisabled}
                aria-describedby={`${uid}rate-hint`}
                onChange={(e) => setRateLimitBurst(e.target.value)}
              />
            </div>
            <p className="field-hint access-key-create-hint" id={`${uid}rate-hint`}>{t("accessKeys.rateZeroHint")}</p>
          </>
        )}
      </div>

      {/* Both optional switches share one row: what each does is in Help. */}
      <div className="access-key-create-toggles">
        {/* What pass-through does is in Help. */}
        <div className="toggle-row access-key-create-pt" data-help="accessKeys.passThroughModeHelp" data-help-controls="" data-guide="window.accessKeys#key-pass-through">
          <label className="toggle-switch">
            <input
              type="checkbox"
              aria-label={t("accessKeys.passThroughMode")}
              aria-description={t("accessKeys.passThroughModeHelp")}
              checked={passThrough}
              onChange={(e) => { setPassThrough(e.target.checked); setPtConfirmed(false); }}
            />
            <span className="toggle-switch-track" />
          </label>
          <div className="toggle-label"><span>{t("accessKeys.passThroughMode")}</span></div>
        </div>

        {/* Optional: apps that take only a server address sign in instead of sending the key. */}
        <div className="toggle-row access-key-create-pt" data-help="oauth.switchHelp" data-help-controls="" data-guide="window.accessKeys#key-oauth">
          <label className="toggle-switch">
            <input
              type="checkbox"
              aria-label={t("oauth.switchLabel")}
              aria-description={t("oauth.switchHelp")}
              checked={oauthEnabled}
              onChange={(e) => setOauthEnabled(e.target.checked)}
            />
            <span className="toggle-switch-track" />
          </label>
          <div className="toggle-label"><span>{t("oauth.switchLabel")}</span></div>
        </div>
      </div>

      {passThrough && (
        <div className="amber-block">
          <p>
            {tRich("accessKeys.createPtWarning", { strong: (c) => <strong>{c}</strong> })}
          </p>
          <div className="toggle-row mt-10">
            <div className="toggle-label"><span>{t("accessKeys.createPtUnderstand")}</span></div>
            <label className="toggle-switch">
              <input
                type="checkbox"
                aria-label={t("accessKeys.createPtUnderstand")}
                data-help="help.createPassThroughAck"
                checked={ptConfirmed}
                onChange={(e) => setPtConfirmed(e.target.checked)}
              />
              <span className="toggle-switch-track" />
            </label>
          </div>
        </div>
      )}

      {error && <div role="alert" className="banner banner-error mt-12">{error}</div>}

      <div className="phx-inline-form-actions">
        <ActionButton icon="add" label={t("accessKeys.create")} help="help.createAccessKeySubmit" busy={saving} disabled={!canSubmit}
          onClick={() => { void submit(); }} className="btn btn-primary btn-sm" />
        <ActionButton icon="undo" label={t("accessKeys.cancel")} help="help.createAccessKeyCancel" busy={saving} onClick={onClose} className="btn btn-outline btn-sm" />
      </div>
    </section>
  );
}
