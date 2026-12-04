import { BusyInput, BusySelect } from "./BusyButton";
import { useEffect, useState } from "react";
import type { GlobalSettings, AgentCliInstance, AgentCliProviderKind, AiImagePreferredStatus } from "../types";
import { api } from "../api";
import { useAccessKeyList } from "../utils/access_key_list";
import { t } from "../i18n";
import { SettingLabel, helpRow } from "../ui/SettingLabel";
import { useNotify } from "../ui/notify";

/** Account kinds whose image API Phoenix calls; the server refuses any other. */
export const IMAGE_PROVIDER_KINDS: ReadonlySet<AgentCliProviderKind> = new Set([
  "chatgpt", "gemini", "grok", "openrouter", "meta", "opencode", "minimax", "qwen",
])

/** Endpoint choices that have the image API, by kind; a stored account without one counts as the second value. */
const IMAGE_ENDPOINTS: Readonly<Record<string, readonly [ReadonlySet<string>, string]>> = {
  chatgpt: [new Set(["global", "us", "eu"]), "global"],
  grok: [new Set(["global"]), "global"],
  opencode: [new Set(["console"]), "zen"],
  minimax: [new Set(["global"]), "global"],
}

export function imageProviderUsable(kind: AgentCliProviderKind, endpointId?: string | null): boolean {
  if (!IMAGE_PROVIDER_KINDS.has(kind)) return false
  const rule = IMAGE_ENDPOINTS[kind]
  return !rule || rule[0].has(endpointId || rule[1])
};

// Image Generation settings. Registers "Phoenix MCP Image Generation" so ai_task.generate_image
// can use the chosen account's image API. The bound access key's revocation, expiry and picture
// scope apply; the task calls no tools. Enable and Use as Default apply directly, as for Data
// Generation, and disabling clears the default (backend).
export function AiImageSettings({
  settings,
  onChange,
  saving,
}: {
  settings: GlobalSettings;
  /** Save a setting; false when it failed (the window reports why). */
  onChange: (key: keyof GlobalSettings, value: boolean | string) => Promise<boolean> | void;
  saving: boolean;
}) {
  const notify = useNotify();
  const accessKeys = useAccessKeyList();
  const [instances, setInstances] = useState<AgentCliInstance[]>([]);
  const [models, setModels] = useState<string[]>([]);
  const [pref, setPref] = useState<AiImagePreferredStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const supported = settings.ai_task_supported !== false;
  const enabled = !!settings.ai_image_enabled;
  const providerId = settings.ai_image_provider_id ?? "";
  const accessKeyId = settings.ai_image_access_key_id ?? "";
  const model = settings.ai_image_model ?? "";
  const accounts = instances.filter((i) => imageProviderUsable(i.kind, i.endpoint_id));
  const noProviders = accounts.length === 0;

  useEffect(() => {
    const loadProviders = () =>
      api.getAgentCliProviders().then((r) => setInstances(r.instances)).catch(() => setInstances([]));
    loadProviders();
    window.addEventListener("phx-agentcli-providers-changed", loadProviders);
    return () => window.removeEventListener("phx-agentcli-providers-changed", loadProviders);
  }, []);

  useEffect(() => {
    if (!providerId) { setModels([]); return; }
    let cancelled = false;
    api.getAgentCliImageModels(providerId)
      .then((r) => { if (!cancelled) setModels(r.models); })
      .catch(() => { if (!cancelled) setModels([]); });
    return () => { cancelled = true; };
  }, [providerId]);

  // The entity exists only while fully configured, so re-read the default when that changes.
  const loadPref = () => {
    if (!supported) { setPref(null); return; }
    api.getAiImagePreferred().then(setPref).catch(() => setPref(null));
  };
  useEffect(() => {
    loadPref();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [supported, enabled, accessKeyId, providerId, model]);

  async function setEnabled(on: boolean) {
    const wasDefault = !!pref?.is_preferred;
    if ((await onChange("ai_image_enabled", on)) === false) return;
    notify(on ? t("settings.aiImageEnabledToast") : wasDefault ? t("settings.aiImageDisabledDefaultToast") : t("settings.aiImageDisabledToast"));
  }

  async function setDefault(on: boolean) {
    // Home Assistant has one default; name the one this replaces, read before the change.
    const replaced = on && pref?.gen_image_entity_id && !pref.is_preferred ? (pref.gen_image_name ?? pref.gen_image_entity_id) : null;
    setBusy(true);
    setError(null);
    try {
      setPref(await (on ? api.setAiImagePreferred() : api.clearAiImagePreferred()));
      notify(on
        ? (replaced ? t("settings.aiImageDefaultReplacedToast", { name: replaced }) : t("settings.aiImageDefaultSetToast"))
        : t("settings.aiImageDefaultClearedToast"));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : t("settings.aiImageSetDefaultFailed"));
      loadPref();
    } finally {
      setBusy(false);
    }
  }

  const defaultReady = !!pref?.entity_id;
  // A model chosen earlier stays listed, so the select never shows a value it lacks.
  const modelChoices = model && !models.includes(model) ? [model, ...models] : models;
  return (
    <div className="phx-settings-form" data-help-text={t("settings.aiImageIntro")}>
      <div className="phx-setting-checks">
        <div className="toggle-row" {...helpRow(t("settings.aiImageEnableHelp"))}>
          <SettingLabel help={t("settings.aiImageEnableHelp")}>
            <span>{t("settings.aiImageEnableLabel")}</span>
            {!supported && <small>{t("settings.aiTaskUnsupported")}</small>}
          </SettingLabel>
          <label className={`toggle-switch${saving || !supported ? " disabled" : ""}`}>
            <BusyInput
              type="checkbox"
              aria-label={t("settings.aiImageEnableLabel")}
              data-help={pref?.is_preferred ? "help.settingsAiImageDisable" : undefined}
              checked={enabled}
              busy={saving || busy} disabled={!supported}
              onChange={(e) => void setEnabled(e.target.checked)}
            />
            <span className="toggle-switch-track" />
          </label>
        </div>
        {supported && (
          <div className={`toggle-row${!defaultReady && !pref?.is_preferred ? " toggle-row-greyed" : ""}`}
            {...helpRow(t(pref?.is_preferred ? "settings.aiImageDefaultOn" : "settings.aiImageDefaultOff"))}>
            <SettingLabel help={t(pref?.is_preferred ? "settings.aiImageDefaultOn" : "settings.aiImageDefaultOff")}>
              <span>{t("settings.aiImageDefaultLabel")}</span>
              {!pref?.is_preferred && !defaultReady && <small>{t("settings.aiImageConfigureFirst")}</small>}
            </SettingLabel>
            <label className="toggle-switch">
              <BusyInput
                type="checkbox"
                aria-label={t("settings.aiImageDefaultLabel")}
                data-help={!pref?.is_preferred && pref?.gen_image_entity_id ? "help.settingsAiImageReplaceDefault" : undefined}
                checked={!!pref?.is_preferred}
                busy={saving || busy} disabled={!defaultReady && !pref?.is_preferred}
                onChange={(e) => void setDefault(e.target.checked)}
              />
              <span className="toggle-switch-track" />
            </label>
          </div>
        )}
      </div>
      {error && <div className="banner banner-error" role="alert">{error}</div>}

      <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("settings.aiImageAccessKeyHelp"))}>
        <SettingLabel help={t("settings.aiImageAccessKeyHelp")}><span>{t("settings.accessKey")}</span></SettingLabel>
        <BusySelect
          aria-label={t("settings.aiImageAccessKeyAria")}
          className="input input-auto"
          value={accessKeyId}
          busy={saving} disabled={!supported}
          onChange={(e) => onChange("ai_image_access_key_id", e.target.value)}
        >
          <option value="">{t("settings.noneChoice")}</option>
          {accessKeys.map((tok) => (
            <option key={tok.id} value={tok.id}>{tok.name}</option>
          ))}
        </BusySelect>
      </div>

      <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("settings.aiImageProviderHelp"))}>
        <SettingLabel help={t("settings.aiImageProviderHelp")}>
          <span>{t("settings.providerAccount")}</span>
          {noProviders && <small>{t("settings.aiImageAddProviderFirst")}</small>}
        </SettingLabel>
        <BusySelect
          aria-label={t("settings.aiImageProviderAria")}
          className="input input-auto"
          value={providerId}
          busy={saving} disabled={(noProviders && !providerId) || !supported}
          onChange={(e) => onChange("ai_image_provider_id", e.target.value)}
        >
          <option value="">{t("settings.noneChoice")}</option>
          {accounts.map((i) => (
            <option key={i.id} value={i.id}>{i.name}</option>
          ))}
        </BusySelect>
      </div>

      <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("settings.aiImageModelHelp"))}>
        <SettingLabel help={t("settings.aiImageModelHelp")}>
          <span>{t("settings.model")}</span>
          {!!providerId && models.length === 0 && <small>{t("settings.aiImageNoModels")}</small>}
        </SettingLabel>
        <BusySelect
          aria-label={t("settings.aiImageModelAria")}
          className="input input-auto"
          value={model}
          busy={saving} disabled={!providerId || !supported}
          onChange={(e) => onChange("ai_image_model", e.target.value)}
        >
          <option value="">{t("settings.noneChoice")}</option>
          {modelChoices.map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </BusySelect>
      </div>
    </div>
  );
}
