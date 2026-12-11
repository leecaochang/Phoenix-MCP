import { BusyInput, BusySelect } from "./BusyButton";
import { useEffect, useState, type ReactNode } from "react";
import type { GlobalSettings, AiEvaluatePreferredStatus } from "../types";
import { api } from "../api";
import { useAccessKeyList } from "../utils/access_key_list";
import { t } from "../i18n";
import { SettingLabel, helpRow } from "../ui/SettingLabel";
import { useNotify } from "../ui/notify";
import { RoutingStatistics } from "./RoutingStatistics";

// The opt-in Decisions entity on its own tab: Home Assistant's Evaluate action, answered by the
// decision provider. It has its own access key, so turning it on never widens another surface's
// key. Without Home Assistant's AI Task integration or a decision provider in use, the controls
// stay disabled and the reason shows beside the switch.
export function AiTaskDecisionsSection({
  settings,
  onChange,
  saving,
  statistics = <RoutingStatistics surface="ai_task" />,
}: {
  settings: GlobalSettings;
  /** Save a setting; false when it failed (the window reports why). */
  onChange: (key: keyof GlobalSettings, value: boolean | string) => Promise<boolean> | void;
  saving: boolean;
  /** The Evaluate counts, or the control that opens them. */
  statistics?: ReactNode;
}) {
  const notify = useNotify();
  const accessKeys = useAccessKeyList();
  // Why the tab cannot be used yet, or null when it can.
  const unavailable = settings.ai_task_supported === false ? t("settings.aiTaskUnsupported")
    : !settings.decision_provider_id ? t("settings.aiDecisionsNeedsProvider", { window: t("workspace.aiProviders") }) : null;
  const [pref, setPref] = useState<AiEvaluatePreferredStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const enabled = !!settings.ai_task_decisions_enabled;
  const accessKeyId = settings.ai_task_decisions_access_key_id ?? "";
  const chosenKey = accessKeys.find((key) => key.id === accessKeyId);
  // Evaluate needs Allow, and pass-through opens up Deny but leaves Confirm as it is.
  const needsCapability = !!chosenKey && (chosenKey.pass_through
    ? chosenKey.cap_service_response === "confirm"
    : chosenKey.cap_service_response !== "allow");

  // The entity exists only while configured, so re-read the default when that changes.
  const loadPref = () => {
    api.getAiEvaluatePreferred().then(setPref).catch(() => setPref(null));
  };
  useEffect(() => {
    if (unavailable) { setPref(null); return; }
    loadPref();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, accessKeyId, settings.decision_provider_id, unavailable]);

  async function setEnabled(on: boolean) {
    if ((await onChange("ai_task_decisions_enabled", on)) === false) return;
    notify(t(on ? "settings.aiDecisionsEnabledToast" : "settings.aiDecisionsDisabledToast"));
  }

  async function setDefault(on: boolean) {
    // Home Assistant has one default; name the one this replaces, read before the change.
    const replaced = on && pref?.evaluate_entity_id && !pref.is_preferred ? (pref.evaluate_name ?? pref.evaluate_entity_id) : null;
    setBusy(true);
    setError(null);
    try {
      setPref(await (on ? api.setAiEvaluatePreferred() : api.clearAiEvaluatePreferred()));
      notify(on
        ? (replaced ? t("settings.aiDecisionsDefaultReplacedToast", { name: replaced }) : t("settings.aiDecisionsDefaultSetToast"))
        : t("settings.aiDecisionsDefaultClearedToast"));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("settings.aiDecisionsSetDefaultFailed"));
      loadPref();
    } finally {
      setBusy(false);
    }
  }

  const defaultReady = !!pref?.entity_id;
  const defaultLocked = !!unavailable || (!defaultReady && !pref?.is_preferred);
  // Why a control is unavailable belongs in Help beside what it does, not under its name.
  const defaultHelp = [
    t(pref?.is_preferred ? "settings.aiDecisionsDefaultOn" : "settings.aiDecisionsDefaultOff"),
    defaultLocked ? t("settings.aiDecisionsConfigureFirst", { setting: t("settings.aiDecisionsEnableLabel") }) : null,
  ].filter(Boolean).join(t("common.sentenceSeparator"));
  const accessKeyHelp = [
    t("settings.aiDecisionsAccessKeyHelp"),
    needsCapability ? t("settings.aiDecisionsCapabilityNote", { capability: t("caps.cap_service_response.label"), mode: t("caps.modeAllow") }) : null,
  ].filter(Boolean).join(t("common.sentenceSeparator"));
  return (
    <div className="phx-settings-form phx-ai-decisions" data-help-text={t("settings.aiDecisionsIntro")}>
      <div className="phx-setting-checks">
        <div className="toggle-row" {...helpRow(t("settings.aiDecisionsEnableHelp"))}>
          <SettingLabel help={t("settings.aiDecisionsEnableHelp")}>
            <span>{t("settings.aiDecisionsEnableLabel")}</span>
            {unavailable && <small>{unavailable}</small>}
          </SettingLabel>
          <label className={`toggle-switch${saving || unavailable ? " disabled" : ""}`}>
            <BusyInput
              type="checkbox"
              aria-label={t("settings.aiDecisionsEnableLabel")}
              checked={enabled}
              busy={saving || busy} disabled={!!unavailable && !enabled}
              onChange={(e) => void setEnabled(e.target.checked)}
            />
            <span className="toggle-switch-track" />
          </label>
        </div>
        <div className={`toggle-row${defaultLocked ? " toggle-row-greyed" : ""}`} {...helpRow(defaultHelp)}>
          <SettingLabel help={defaultHelp}>
            <span>{t("settings.aiDecisionsDefaultLabel")}</span>
          </SettingLabel>
          <label className="toggle-switch">
            <BusyInput
              type="checkbox"
              aria-label={t("settings.aiDecisionsDefaultLabel")}
              data-help={!pref?.is_preferred && pref?.evaluate_entity_id ? "help.settingsAiDecisionsReplaceDefault" : undefined}
              checked={!!pref?.is_preferred}
              busy={saving || busy} disabled={defaultLocked}
              onChange={(e) => void setDefault(e.target.checked)}
            />
            <span className="toggle-switch-track" />
          </label>
        </div>
      </div>
      {error && <div className="banner banner-error" role="alert">{error}</div>}

      <div className="toggle-row toggle-row-stacked-control" {...helpRow(accessKeyHelp)}>
        <SettingLabel help={accessKeyHelp}>
          <span>{t("settings.accessKey")}</span>
        </SettingLabel>
        <BusySelect
          aria-label={t("settings.aiDecisionsAccessKeyAria")}
          className="input input-auto"
          value={accessKeyId}
          busy={saving} disabled={!!unavailable}
          onChange={(e) => onChange("ai_task_decisions_access_key_id", e.target.value)}
        >
          <option value="">{t("settings.noneChoice")}</option>
          {accessKeys.map((key) => (
            <option key={key.id} value={key.id}>{key.name}</option>
          ))}
        </BusySelect>
      </div>
      {statistics}
    </div>
  );
}
