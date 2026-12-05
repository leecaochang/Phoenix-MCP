/**
 * The Settings workspace's windows, around the shared state in
 * `shell/settings.tsx`: AI Providers (provider accounts, model catalog checks
 * and the Decision Provider), Agent Chat, Home Assistant (Voice Agent, AI Task
 * and Assist Tool Provider on local tabs), Safety (kill switch, MESA mode and
 * Data Management), Logs and Notifications, and General. Every window offers
 * Find Setting on the toolbar; a change that fails is reported in the window
 * where it was made.
 */

import { useContext, useEffect, useId, useState, useSyncExternalStore, type KeyboardEvent, type ReactNode } from "react";
import { AgentCliSettings } from "../components/AgentCliSettings";
import { AiTaskSettings } from "../components/AiTaskSettings";
import { AiImageSettings } from "../components/AiImageSettings";
import { AiTaskDecisionsSection } from "../components/AiTaskDecisionsSection";
import { AssistBridgeSettings } from "../components/AssistBridgeSettings";
import { BusyInput, BusySelect } from "../components/BusyButton";
import { ErrorMsg, Loading } from "../components/common";
import { ConversationSettings } from "../components/ConversationSettings";
import { DEBUG_CAPTURE_ALL_SETTING } from "../edition/active";
import { DecisionProviderSettings } from "../components/DecisionProviderSettings";
import { KillSwitch } from "../components/KillSwitch";
import { LlmProviderSettings } from "../components/LlmProviderSettings";
import { AUDIT_TOGGLES, LoggingSettings, PRIVACY_TOGGLES } from "../components/LoggingSettings";
import { NotificationSettings } from "../components/NotificationSettings";
import { RoutingStatistics, RoutingStatisticsContent } from "../components/RoutingStatistics";
import type { RoutingSurface } from "../types";
import { VoiceAgentSettings } from "../components/VoiceAgentSettings";
import { DEFAULT_WIPE_SCOPES, WIPE_SCOPES, WipeConfirmModal, type WipeScopes } from "../components/WipeConfirmModal";
import { LANGUAGES, LANGUAGE_AUTO, t, tn } from "../i18n";
import { tPlain } from "../i18n/rich";
import { injectSessionBlocked, subscribeInjectCompatibility } from "../inject/compatibility";
import { usePanelDataOrNull } from "../shell/PanelData";
import { useFindSettingTool, useSettings, useSettingsChange, type Theme } from "../shell/settings";
import { HOME_TAB_LABEL_KEYS, HOME_TABS, SETTINGS_WINDOW_TITLE_KEYS, type HomeTab, type SettingsWindowId } from "../shell/settingsIndex";
import { WindowPlaceContext, useToolbarTools, type Tool } from "../shell/tools";
import { ControllerContext } from "../shell/dock/TitleBar";
import { useWindowToggle } from "../shell/windowTools";
import { ActionButton } from "../ui/ActionButton";
import { palettesByName, readPalette, setPalette, subscribeTheme, type Palette } from "../ui/theme";
import { Segmented } from "../ui/Segmented";
import { SettingLabel, helpRow } from "../ui/SettingLabel";
import type { IconName } from "../ui/Icon";
import { JS_BUILD } from "../version";
import { HealthSettingsBody } from "./HealthView";
import { Disclosure } from "../ui/Disclosure";

// The theme values stay lowercase internally (they are the stored setting), so
// the button captions are a lookup rather than a capitalization of the value.
const THEME_SEGMENTS: Theme[] = ["light", "auto", "dark"];
const THEME_ICONS: Record<Theme, IconName> = { light: "themeLight", auto: "themeAuto", dark: "themeDark" };
const THEME_LABEL_KEYS: Record<Theme, string> = {
  light: "settings.themeLight",
  auto: "settings.themeAuto",
  dark: "settings.themeDark",
};

const PALETTE_LABEL_KEYS: Record<Palette, string> = {
  spartan: "settings.colorTheme.spartan",
  wayfinding: "settings.colorTheme.wayfinding",
  framed: "settings.colorTheme.framed",
  mist: "settings.colorTheme.mist",
  office: "settings.colorTheme.office",
  aubergine: "settings.colorTheme.aubergine",
  autumn: "settings.colorTheme.autumn",
};

/** Offer Find Setting, and any tools of the window's own, on the toolbar. */
function useSettingsTools(window: SettingsWindowId, own: Tool[] = []): void {
  // Find Setting belongs to Settings; a Settings window floating in Logs offers no tools of its own.
  const inSettings = (useContext(WindowPlaceContext)?.workspace ?? "settings") === "settings";
  const find = useFindSettingTool();
  useToolbarTools(inSettings ? [{ id: window, label: t(SETTINGS_WINDOW_TITLE_KEYS[window]), tools: [...(find ? [find] : []), ...own] }] : []);
}

/** A window's frame: the settings once loaded, and the error of a change made here. */
function SettingsBody({ error, children }: { error: string | null; children: ReactNode }) {
  return (
    <div className="phx-window-pad phx-settings">
      {error && <div className="banner banner-error" role="alert">{error}</div>}
      {children}
    </div>
  );
}

/** A window with no settings yet: waiting for them, or saying the read failed and offering another. */
function SettingsPending() {
  const panel = usePanelDataOrNull();
  if (!panel?.settingsError) return <Loading />;
  return (
    <div className="phx-window-pad phx-settings">
      <ErrorMsg msg={panel.settingsError} />
      <ActionButton icon="refresh" label={t("conversations.retry")} className="btn btn-sm" help="shell.retrySettingsHelp" onClick={panel.retrySettings} />
    </div>
  );
}

export function AiProvidersWindow() {
  const { settings, saving, change, error } = useSettingsChange();
  const s = useSettings();
  // Adding an account opens on request, from the toolbar or Find Setting.
  const [adding, setAdding] = useState(false);
  const revealedAdd = s?.revealed?.id === "providerAdd" ? s.revealed.n : 0;
  useEffect(() => { if (revealedAdd) setAdding(true); }, [revealedAdd]);
  useSettingsTools("settingsProviders", [
    { id: "addAccount", label: t("settings.addAccount"), icon: "add", help: "settings.addAccountHelp", pressed: adding, onSelect: () => setAdding((open) => !open) },
  ]);
  if (!settings) return <SettingsPending />;
  return (
    <SettingsBody error={error}>
      <LlmProviderSettings settings={settings} onChange={change} saving={saving} adding={adding} onAddingChange={setAdding} />
      <Disclosure title={t("routing.providerSection")} guide="window.settingsProviders#decision-provider" help="routing.providerSectionHelp">
        <DecisionProviderSettings settings={settings} onChange={change} saving={saving} />
      </Disclosure>
    </SettingsBody>
  );
}

export function AgentChatSettingsWindow() {
  const { settings, saving, change, error } = useSettingsChange();
  useSettingsTools("settingsChat");
  if (!settings) return <SettingsPending />;
  return (
    <SettingsBody error={error}>
      <AgentCliSettings
        routingMode={settings.agentcli_routing_mode}
        onRoutingChange={(value) => change("agentcli_routing_mode", value)}
        memoryChars={settings.agentcli_memory_chars}
        onMemoryCharsChange={(n) => change("agentcli_memory_chars", n)}
        maxIterations={settings.agentcli_max_iterations}
        onMaxIterationsChange={(n) => change("agentcli_max_iterations", n)}
        globalVisible={settings.agentcli_global}
        onGlobalChange={(v) => change("agentcli_global", v)}
        conversationStyle={settings.agentcli_conversation_style}
        onConversationStyleChange={(v) => change("agentcli_conversation_style", v)}
        detailLevel={settings.agentcli_detail_level}
        onDetailLevelChange={(v) => change("agentcli_detail_level", v)}
        homeFocused={settings.agentcli_home_focused}
        onHomeFocusedChange={(v) => change("agentcli_home_focused", v)}
        saving={saving}
        statistics={<RoutingStatisticsButton surface="chat" />}
      />
    </SettingsBody>
  );
}

/** Each surface's routing counts float over Settings in a window of their own. */
const STATISTICS_WINDOW = { chat: "chatRoutingStatistics", voice: "voiceRoutingStatistics", ai_task: "aiTaskRoutingStatistics" } as const;

/**
 * Show Routing Statistics: opens and closes the surface's counts floating over the
 * workspace. Where the workspace has no such window, as outside
 * the shell, the counts unfold in place instead.
 */
function RoutingStatisticsButton({ surface }: { surface: RoutingSurface }) {
  const id = STATISTICS_WINDOW[surface];
  const toggle = useWindowToggle(id);
  const controller = useContext(ControllerContext);
  if (!toggle || !controller?.windows.includes(id)) return <RoutingStatistics surface={surface} />;
  return (
    <div className="phx-window-actions phx-window-actions-end routing-statistics-open">
      <ActionButton icon="statistics" label={t(surface === "ai_task" ? "routingStats.aiTaskShow" : "routingStats.show")}
        className="btn btn-outline btn-sm" help={surface === "ai_task" ? "routingStats.aiTaskShowHelp" : "routingStats.showHelp"}
        pressed={toggle.open} onClick={toggle.toggle} />
    </div>
  );
}

export function ChatRoutingStatisticsWindow() {
  return <div className="phx-window-pad"><RoutingStatisticsContent surface="chat" /></div>;
}

export function VoiceRoutingStatisticsWindow() {
  return <div className="phx-window-pad"><RoutingStatisticsContent surface="voice" /></div>;
}

export function AiTaskRoutingStatisticsWindow() {
  return <div className="phx-window-pad"><RoutingStatisticsContent surface="ai_task" /></div>;
}

/** What each tab is for, shown in Help over the tab and its empty space. */
const HOME_TAB_HELP_KEYS: Record<HomeTab, string> = {
  voice: "settings.voiceIntro", aiTask: "settings.aiTaskIntro", aiImage: "settings.aiImageIntro",
  aiDecisions: "settings.aiDecisionsIntro", assist: "settings.assistIntro",
};
/** Each tab's section on the Home Assistant page of the Guide. */
const HOME_TAB_GUIDE: Record<HomeTab, string> = {
  voice: "window.settingsHome#voice-agent", aiTask: "window.settingsHome#ai-task", aiImage: "window.settingsHome#ai-image",
  aiDecisions: "window.settingsHome#ai-decisions", assist: "window.settingsHome#assist-tool-provider",
};

/** Voice Agent, Data Generation, Image Generation, Decisions and Assist Tool Provider on local tabs; each keeps its state while another is shown. */
export function HomeAssistantWindow() {
  const s = useSettings();
  const { settings, saving, change, saveForResult, error } = useSettingsChange();
  useSettingsTools("settingsHome");
  // The window can be open in two workspaces at once, so each keeps ids of its own.
  const uid = useId();
  const tabId = (tab: HomeTab) => `phx-home-tab-${tab}-${uid}`;
  const panelId = (tab: HomeTab) => `phx-home-panel-${tab}-${uid}`;
  if (!s || !settings) return <SettingsPending />;
  const current = s.homeTab;
  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    const at = HOME_TABS.indexOf(current);
    const next = e.key === "ArrowRight" ? HOME_TABS[(at + 1) % HOME_TABS.length]
      : e.key === "ArrowLeft" ? HOME_TABS[(at + HOME_TABS.length - 1) % HOME_TABS.length]
        : e.key === "Home" ? HOME_TABS[0] : e.key === "End" ? HOME_TABS[HOME_TABS.length - 1] : null;
    if (!next) return;
    e.preventDefault();
    s.setHomeTab(next);
    (e.currentTarget.parentElement?.querySelector(`[id="${tabId(next)}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <SettingsBody error={error}>
      <div className="phx-local-tabs" role="tablist" aria-label={t("workspace.homeAssistant")}>
        {HOME_TABS.map((tab) => (
          <button key={tab} id={tabId(tab)} type="button" role="tab" className="phx-local-tab" aria-selected={tab === current} data-guide={HOME_TAB_GUIDE[tab]}
            data-help-text={tPlain(HOME_TAB_HELP_KEYS[tab])}
            aria-controls={panelId(tab)} tabIndex={tab === current ? 0 : -1} onClick={() => s.setHomeTab(tab)} onKeyDown={onKeyDown}>
            {t(HOME_TAB_LABEL_KEYS[tab])}
          </button>
        ))}
      </div>
      <div id={panelId("voice")} role="tabpanel" aria-labelledby={tabId("voice")} hidden={current !== "voice"}>
        <VoiceAgentSettings settings={settings} onChange={change} onSave={saveForResult} saving={saving} onRefresh={s.refresh}
          statistics={<RoutingStatisticsButton surface="voice" />} />
      </div>
      <div id={panelId("aiTask")} role="tabpanel" aria-labelledby={tabId("aiTask")} hidden={current !== "aiTask"}>
        <AiTaskSettings settings={settings} onChange={change} saving={saving} />
      </div>
      <div id={panelId("aiImage")} role="tabpanel" aria-labelledby={tabId("aiImage")} hidden={current !== "aiImage"}>
        <AiImageSettings settings={settings} onChange={change} saving={saving} />
      </div>
      <div id={panelId("aiDecisions")} role="tabpanel" aria-labelledby={tabId("aiDecisions")} hidden={current !== "aiDecisions"}>
        <AiTaskDecisionsSection settings={settings} onChange={change} saving={saving}
          statistics={<RoutingStatisticsButton surface="ai_task" />} />
      </div>
      <div id={panelId("assist")} role="tabpanel" aria-labelledby={tabId("assist")} hidden={current !== "assist"}>
        <AssistBridgeSettings settings={settings} onChange={change} saving={saving} />
      </div>
    </SettingsBody>
  );
}

export function SafetyWindow() {
  const { settings, saving, change, error } = useSettingsChange();
  const [scopes, setScopes] = useState<WipeScopes>(DEFAULT_WIPE_SCOPES);
  const [showWipe, setShowWipe] = useState(false);
  useSettingsTools("settingsSafety");
  if (!settings) return <SettingsPending />;
  const nothingSelected = !scopes.core && !scopes.providers && !scopes.mesa;
  // The warning about Enforced without profiles applies only while Enforced is chosen.
  const mesaModeHelp = settings.mesa_mode === "enforced"
    ? `${t("settings.mesaModeHelp")}${t("common.sentenceSeparator")}${t("settings.mesaEnforcedWarning")}`
    : t("settings.mesaModeHelp");
  return (
    <SettingsBody error={error}>
      <div className="phx-kill-switch">
        <KillSwitch settings={settings} onToggle={(value) => change("kill_switch", value)} saving={saving} />
      </div>
      {/* What the modes do, and what Enforced means without profiles, is in Help. */}
      <div className="toggle-row toggle-row-stacked-control" {...helpRow(mesaModeHelp)}>
        <SettingLabel help={mesaModeHelp}><span>{t("settings.mesaModeLabel")}</span></SettingLabel>
        <BusySelect aria-label={t("settings.mesaModeAria")} className="input input-auto" value={settings.mesa_mode} busy={saving}
          onChange={(e) => change("mesa_mode", e.target.value)}>
          <option value="off" data-help="settings.mesaModeOffHelp">{t("settings.mesaModeOff")}</option>
          <option value="advisory" data-help="settings.mesaModeAdvisoryHelp">{t("settings.mesaModeAdvisory")}</option>
          <option value="enforced" data-help="settings.mesaModeEnforcedHelp">{t("settings.mesaModeEnforced")}</option>
        </BusySelect>
      </div>
      <Disclosure title={t("settings.dataCard")} guide="window.settingsSafety#data-management" help="settings.dataCardHelp">
        {/* The choices form one group, without rules between them. */}
        <div className="phx-setting-checks">
          {WIPE_SCOPES.map((scope) => (
            <div key={scope.key} className="toggle-row" {...helpRow(t(scope.helpKey))}>
              <SettingLabel help={t(scope.helpKey)}><span>{t(scope.labelKey)}</span></SettingLabel>
              <label className="toggle-switch">
                <input type="checkbox" aria-label={t(scope.labelKey)} checked={scopes[scope.key]}
                  onChange={(e) => setScopes((prev) => ({ ...prev, [scope.key]: e.target.checked }))} />
                <span className="toggle-switch-track" />
              </label>
            </div>
          ))}
        </div>
        <div className="phx-window-actions phx-window-actions-end">
          <ActionButton icon="delete" label={t("settings.wipeSubmit")} className="btn btn-danger btn-sm" disabled={nothingSelected}
            help="settings.wipeSubmitHelp" onClick={() => setShowWipe(true)} />
        </div>
      </Disclosure>
      {showWipe && <WipeConfirmModal scopes={scopes} onWiped={() => window.location.reload()} onClose={() => setShowWipe(false)} />}
    </SettingsBody>
  );
}

export function LogsSettingsWindow() {
  const { settings, saving, change, error } = useSettingsChange();
  useSettingsTools("settingsLogs");
  const auditId = useId();
  const debugId = useId();
  if (!settings) return <SettingsPending />;
  const greyed = settings.disable_all_logging ? " toggle-row-greyed" : "";
  return (
    <SettingsBody error={error}>
      <div className="phx-settings-columns">
        <section aria-labelledby={auditId}>
          <h3 id={auditId} className="phx-section-title">{t("shell.tabAudit")}</h3>
          <LoggingSettings settings={settings} onToggle={change} saving={saving} only={AUDIT_TOGGLES} />
          <div className={`toggle-row toggle-row-stacked-control${greyed}`} {...helpRow(t("settings.flushIntervalHelp"))}>
            <SettingLabel help={t("settings.flushIntervalHelp")}><span>{t("settings.flushIntervalLabel")}</span></SettingLabel>
            <BusySelect aria-label={t("settings.flushIntervalLabel")} className="input input-auto" value={settings.audit_flush_interval}
              busy={saving} disabled={settings.disable_all_logging} onChange={(e) => change("audit_flush_interval", Number(e.target.value))}>
              <option value={0}>{t("common.never")}</option>
              {[5, 10, 15, 30, 60].map((n) => <option key={n} value={n}>{tn("settings.flushEveryMinutes", n)}</option>)}
            </BusySelect>
          </div>
          <div className={`toggle-row toggle-row-stacked-control${greyed}`} {...helpRow(t("settings.maxLogEntriesHelp"))}>
            <SettingLabel help={t("settings.maxLogEntriesHelp")}><span>{t("settings.maxLogEntriesLabel")}</span></SettingLabel>
            <BusySelect aria-label={t("settings.maxLogEntriesLabel")} className="input input-auto" value={settings.audit_log_maxlen}
              busy={saving} disabled={settings.disable_all_logging} onChange={(e) => change("audit_log_maxlen", Number(e.target.value))}>
              <option value={100}>100</option>
              <option value={1000}>1,000</option>
              <option value={5000}>5,000</option>
              <option value={10000}>10,000</option>
            </BusySelect>
          </div>
        </section>
        {/* The Conversation Log's settings fold under its name. */}
        <Disclosure title={t("conversations.title")} guide="window.settingsLogs#conversation-log" help="conversations.settingsHelp">
          <ConversationSettings settings={settings} saving={saving} onChange={change} />
        </Disclosure>
        {/* Only an edition that keeps every integration's debug records offers this. */}
        {DEBUG_CAPTURE_ALL_SETTING && (
          <section aria-labelledby={debugId}>
            <h3 id={debugId} className="phx-section-title">{t("settings.debugCaptureSection")}</h3>
            <div className="toggle-row" {...helpRow(t("settings.debugCaptureAllHelp"))}>
              <SettingLabel help={t("settings.debugCaptureAllHelp")}><span>{t("settings.debugCaptureAllLabel")}</span></SettingLabel>
              <label className={`toggle-switch${saving ? " disabled" : ""}`}>
                <BusyInput type="checkbox" aria-label={t("settings.debugCaptureAllLabel")} checked={settings.debug_capture_all === true}
                  busy={saving} onChange={(e) => change("debug_capture_all", e.target.checked)} />
                <span className="toggle-switch-track" />
              </label>
            </div>
          </section>
        )}
      </div>
      <Disclosure title={t("settings.privacySection")} guide="window.settingsLogs#privacy" help="settings.privacySectionHelp">
        <LoggingSettings settings={settings} onToggle={change} saving={saving} only={PRIVACY_TOGGLES} />
      </Disclosure>
      <Disclosure title={t("settings.haNotifications")} guide="window.settingsLogs#notifications" help="settings.haNotificationsHelp">
        <NotificationSettings settings={settings} onToggle={change} saving={saving} />
      </Disclosure>
    </SettingsBody>
  );
}

/**
 * Health Checkup: the switch that offers it at all, then, while it is on, the account and model
 * the Health agent, the scan summary and model judgement use, and the thresholds and sections
 * every scan ranks by. All of it is shared by every administrator.
 */
export function HealthCheckupSettingsWindow() {
  const { settings, saving, change, error } = useSettingsChange();
  useSettingsTools("settingsHealth");
  if (!settings) return <SettingsPending />;
  const on = settings.health_enabled !== false;
  return (
    <SettingsBody error={error}>
      <div className="toggle-row" {...helpRow(t("settings.healthHelp"))}>
        <SettingLabel help={t("settings.healthHelp")}><span>{t("settings.healthEnableLabel")}</span></SettingLabel>
        <label className={`toggle-switch${saving ? " disabled" : ""}`}>
          <BusyInput type="checkbox" aria-label={t("settings.healthEnableLabel")} checked={on} busy={saving}
            onChange={(e) => change("health_enabled", e.target.checked)} />
          <span className="toggle-switch-track" />
        </label>
      </div>
      {on ? <HealthSettingsBody /> : <p className="conversation-secondary">{t("settings.healthOffNote")}</p>}
    </SettingsBody>
  );
}

export function GeneralSettingsWindow() {
  const s = useSettings();
  const palette = useSyncExternalStore(subscribeTheme, readPalette);
  const { settings, saving, change, error } = useSettingsChange();
  const injectBlocked = useSyncExternalStore(subscribeInjectCompatibility, injectSessionBlocked);
  useSettingsTools("settingsGeneral");
  const injectHelpId = useId();
  if (!s || !settings) return <SettingsPending />;
  const info = s.info;
  return (
    <SettingsBody error={error}>
      <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("settings.languageHelp"))}>
        <SettingLabel help={t("settings.languageHelp")}><span>{t("settings.languageLabel")}</span></SettingLabel>
        <select aria-label={t("settings.languageLabel")} className="input input-auto" value={s.language} onChange={(e) => s.onLanguageChange(e.target.value)}>
          {/* Each language is named in itself, so someone who cannot read
              the current UI language can still find their own. */}
          <option value={LANGUAGE_AUTO}>{t("settings.languageAuto")}</option>
          {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.endonym}</option>)}
        </select>
      </div>
      <div className="toggle-row" {...helpRow(t("settings.themeHelp"))}>
        <SettingLabel help={t("settings.themeHelp")}><span>{t("settings.themeLabel")}</span></SettingLabel>
        <Segmented label={t("settings.themeLabel")} value={s.theme} onChange={(mode) => s.onThemeChange(mode)}
          segments={THEME_SEGMENTS.map((mode) => ({ value: mode, label: t(THEME_LABEL_KEYS[mode]), icon: THEME_ICONS[mode] }))} />
      </div>
      <div className="toggle-row toggle-row-stacked-control" {...helpRow(t("settings.colorThemeHelp"))}>
        <SettingLabel help={t("settings.colorThemeHelp")}><span>{t("settings.colorThemeLabel")}</span></SettingLabel>
        <select aria-label={t("settings.colorThemeLabel")} className="input input-auto" value={palette} onChange={(e) => setPalette(e.target.value as Palette)}>
          {palettesByName().map((p) => <option key={p} value={p}>{t(PALETTE_LABEL_KEYS[p])}</option>)}
        </select>
      </div>
      {/* A rule sets the presets and profile buttons apart; no heading names them. */}
      <hr className="settings-divider" />
      {/* The two switches form one group, without a rule between them. */}
      <div className="phx-setting-checks">
        <div className="toggle-row" {...helpRow(t("settings.presetsHelp"))}>
          <SettingLabel help={t("settings.presetsHelp")}><span>{t("settings.presetsLabel")}</span></SettingLabel>
          <label className={`toggle-switch${saving ? " disabled" : ""}`}>
            <BusyInput type="checkbox" aria-label={t("settings.presetsLabel")} checked={settings.access_key_presets_enabled} busy={saving}
              onChange={(e) => change("access_key_presets_enabled", e.target.checked)} />
            <span className="toggle-switch-track" />
          </label>
        </div>
        <div className="toggle-row" {...helpRow(t("settings.injectHelp"))}>
          {/* Why the switch is off stays in the window; what it does is in Help. */}
          <SettingLabel help={injectBlocked ? null : t("settings.injectHelp")} helpId={injectHelpId}>
            <span>{t("settings.injectLabel")}</span>
            {injectBlocked && <small id={injectHelpId}>{t("settings.injectUnavailable")}</small>}
          </SettingLabel>
          <label className={`toggle-switch${saving || injectBlocked ? " disabled" : ""}`}>
            <BusyInput type="checkbox" aria-label={t("settings.injectLabel")} aria-describedby={injectHelpId}
              checked={settings.mesa_inject_enabled && !injectBlocked} busy={saving} disabled={injectBlocked}
              onChange={(e) => change("mesa_inject_enabled", e.target.checked)} />
            <span className="toggle-switch-track" />
          </label>
        </div>
      </div>
      <details className="phx-fold phx-disclosure">
        <summary data-settings-anchor="about" data-help="settings.aboutHelp">{t("settings.about")}</summary>
        <div className="phx-disclosure-body settings-info-list" data-help-text={tPlain("settings.infoStorageNote")}>
          <div><strong>{t("settings.infoEditionLabel")}</strong> {info ? t(info.edition === "pro" ? "settings.editionPro" : "settings.editionMarketplace") : "..."}</div>
          <div><strong>{t("settings.infoVersionLabel")}</strong> {info?.version ?? "..."}</div>
          <div><strong>{t("settings.infoJsBuildLabel")}</strong> {JS_BUILD}</div>
          <div><strong>{t("settings.infoMinHaLabel")}</strong> {info?.minHaVersion ?? "..."}</div>
          <div>
            <a href={info?.githubUrl ?? "#"} target="_blank" rel="noopener noreferrer" className="settings-info-link" data-help="settings.githubHelp">{t("settings.infoGithubLink")}</a>
          </div>
          {info && (
            <div>
              {info.edition === "pro"
                ? <a href={info.otherEditionUrl} target="_blank" rel="noopener noreferrer" className="settings-info-link" data-help="settings.marketplaceEditionHelp">{t("settings.infoMarketplaceEditionLink")}</a>
                : <a href={info.otherEditionUrl} target="_blank" rel="noopener noreferrer" className="settings-info-link" data-help="settings.proEditionHelp">{t("settings.infoProEditionLink")}</a>}
            </div>
          )}
        </div>
      </details>
    </SettingsBody>
  );
}
