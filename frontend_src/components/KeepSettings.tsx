import { useContext, useEffect, useState } from "react";
import { api } from "../api";
import { localeDateTimeShort, t } from "../i18n";
import { OpenGuideContext } from "../shell/openGuide";
import type { KeepSettingsState } from "../types";
import { ActionButton } from "../ui/ActionButton";
import { Disclosure } from "../ui/Disclosure";
import { SettingLabel, helpRow } from "../ui/SettingLabel";
import { ErrorMsg } from "./common";
import { Modal } from "./Modal";

/** The Guide section with the steps for changing editions. */
const GUIDE_TOPIC = "topic.pro";
const GUIDE_ANCHOR = "change-editions";

/**
 * Keep Settings: the choice to keep keys, sign-ins and settings the next time Phoenix is removed, within a day.
 * Whether provider accounts are kept is part of the choice, so its switch is locked until the choice ends:
 * taken back here, or used by the removal before Phoenix was added again.
 */
export function KeepSettingsCard() {
  const [state, setState] = useState<KeepSettingsState | null>(null);
  const [providers, setProviders] = useState(true);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const failed = (e: unknown) => setError(e instanceof Error ? e.message : t("settings.keepFailed"));
  useEffect(() => {
    let live = true;
    api.getKeepSettings().then((next) => { if (live) setState(next); }, (e: unknown) => { if (live) failed(e); });
    return () => { live = false; };
  }, []);
  const included = state?.active ? state.providers === true : providers;
  const locked = !state || state.active;

  async function cancel() {
    setBusy(true);
    setError(null);
    try {
      const next = await api.cancelKeepSettings();
      setProviders(included);
      setState(next);
    } catch (e: unknown) {
      failed(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Disclosure title={t("settings.keepCard")} guide={`${GUIDE_TOPIC}#${GUIDE_ANCHOR}`} help="settings.keepCardHelp">
      {state?.active && state.expires_at && <p role="status">{t("settings.keepActive", { time: localeDateTimeShort(state.expires_at) })}</p>}
      <div className="toggle-row" {...helpRow(t("settings.keepProvidersHelp"))}>
        <SettingLabel help={t("settings.keepProvidersHelp")}><span>{t("settings.keepProvidersLabel")}</span></SettingLabel>
        <label className={`toggle-switch${locked ? " disabled" : ""}`}>
          <input type="checkbox" aria-label={t("settings.keepProvidersLabel")} checked={included} disabled={locked}
            onChange={(e) => setProviders(e.target.checked)} />
          <span className="toggle-switch-track" />
        </label>
      </div>
      {error && <ErrorMsg msg={error} />}
      <div className="phx-window-actions phx-window-actions-end phx-keep-settings">
        {state?.active ? (
          <ActionButton icon="undo" label={t("settings.keepCancel")} className="btn btn-outline btn-sm" help="settings.keepCancelHelp"
            onClick={() => void cancel()} busy={busy} />
        ) : (
          <ActionButton icon="success" label={t("settings.keepSubmit")} className="btn btn-primary btn-sm" help="settings.keepCardHelp"
            onClick={() => setAsking(true)} disabled={!state} />
        )}
      </div>
      {asking && <KeepSettingsModal providers={providers} onClose={() => setAsking(false)} onChosen={(next) => { setState(next); setError(null); setAsking(false); }} />}
    </Disclosure>
  );
}

/** The typed KEEP confirmation: what stays and ends, what happens to provider accounts, and where what is kept lies. */
export function KeepSettingsModal({ providers, onChosen, onClose }: { providers: boolean; onChosen: (state: KeepSettingsState) => void; onClose: () => void }) {
  const openGuide = useContext(OpenGuideContext);
  const [typed, setTyped] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function choose() {
    setSaving(true);
    setError(null);
    try {
      onChosen(await api.chooseKeepSettings(providers));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("settings.keepFailed"));
      setSaving(false);
    }
  }

  return (
    <Modal titleId="keep-title" onClose={saving ? undefined : onClose} overWorkspace>
      <h3 className="modal-title" id="keep-title">{t("settings.keepCard")}</h3>
      <p className="modal-body-text">{t("settings.keepDialogKeeps")}</p>
      <p className="modal-body-text">{t("settings.keepDialogEnds")}</p>
      <p className="modal-body-text"><strong>{t(providers ? "settings.keepWarning" : "settings.keepWarningNoProviders")}</strong></p>
      {openGuide && (
        // The dialog lies over the Guide, so it makes way for the page it opens.
        <p className="modal-body-text">
          <a href="#" onClick={(e) => { e.preventDefault(); if (saving) return; onClose(); openGuide(GUIDE_TOPIC, GUIDE_ANCHOR); }}>
            {t("settings.keepGuideLink")}
          </a>
        </p>
      )}
      <div className="field settings-toggle-mt">
        <label htmlFor="keep-confirm-input">{t("settings.keepTypeConfirm")}</label>
        <input id="keep-confirm-input" className="input" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="KEEP" autoFocus />
      </div>
      {error && <div className="banner banner-error" role="alert">{error}</div>}
      <div className="modal-actions">
        <ActionButton icon="undo" label={t("settings.cancel")} className="btn btn-outline btn-sm" onClick={onClose} busy={saving} />
        <ActionButton icon="success" label={saving ? t("settings.keepBusy") : t("settings.keepSubmit")} className="btn btn-primary btn-sm"
          onClick={() => void choose()} disabled={typed !== "KEEP"} busy={saving} />
      </div>
    </Modal>
  );
}
