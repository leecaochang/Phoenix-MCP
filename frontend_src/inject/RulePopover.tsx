import { ErrorBoundary } from "../components/ErrorBoundary";
/**
 * The small guardrail window the in-context buttons open on Home Assistant's own entity, device,
 * area and integration pages: the target's name, the five-button control, and what Inherit gives it.
 * Defines a build-suffixed <phx-rule-popover-*> element (RULE_POPOVER_TAG) with its own shadow
 * root. Lazy-loaded by inject/index.ts on first use.
 *
 * The host element is fixed and full-viewport so the dialog stays independent of the page's layout.
 */
import { useEffect, useRef, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import type { EffectiveRule, RuleLevel, RuleMode } from "../types";
import { api } from "../api";
import { Modal, ModalHeader } from "../components/Modal";
import { RuleSelector, RulesLockedContext } from "../components/RuleSelector";
import { ErrorMsg, Loading } from "../components/common";
import PANEL_CSS from "../phoenix-mcp-panel.css?inline";
import THEMES_CSS from "../themes.css?inline";
import { ensurePhoenixFont } from "../ui/fonts";
import { applyThemeClass, resolveThemeClass } from "../ui/theme";
import { hasMessage, loadTranslations, registerLanguageRoot, resolveLanguage, t } from "../i18n";
import { announceRulesChanged, inheritedText } from "../utils/guardrails";
import { JS_BUILD } from "../version";

export const RULE_POPOVER_TAG = `phx-rule-popover-${JS_BUILD.replaceAll(".", "-")}`;

/** The levels a button can stand on; Home Assistant has no page for a domain. */
export const BUTTON_LEVELS: readonly RuleLevel[] = ["entities", "devices", "areas", "integrations"];

export function parseButtonLevel(raw: string | null): RuleLevel {
  return BUTTON_LEVELS.find((level) => level === raw) ?? "entities";
}

function pageHass(): any {
  try {
    return (document.querySelector("home-assistant") as any)?.hass ?? null;
  } catch {
    return null;
  }
}

async function ensureStrings(): Promise<void> {
  if (hasMessage("rules.windowTitle")) return;
  const hass = pageHass();
  if (hass) await loadTranslations(hass, resolveLanguage(hass));
}

/** What people call the place an inherited rule is set. Devices and areas are named as Home Assistant names them. */
function sourceName(rule: EffectiveRule): string {
  if (!rule.level || rule.level === "unreadable" || !rule.key) return "";
  if (rule.level === "devices") {
    const device = pageHass()?.devices?.[rule.key];
    return device?.name_by_user || device?.name || rule.key;
  }
  if (rule.level === "areas") return pageHass()?.areas?.[rule.key]?.name || rule.key;
  return rule.key;
}

export function RulePopoverApp({ level, ruleKey, label, onClose }: {
  level: RuleLevel;
  ruleKey: string;
  label: string;
  onClose: () => void;
}) {
  const [own, setOwn] = useState<RuleMode | null | undefined>(undefined);
  const [inherited, setInherited] = useState<EffectiveRule | null>(null);
  const [error, setError] = useState<string | null>(null);
  // An unreadable rules file refuses every change, so the control says so instead of failing on use.
  const [unreadable, setUnreadable] = useState(false);
  const [ready, setReady] = useState(() => hasMessage("rules.windowTitle"));
  /** The target's own rule as the server last gave or took it; a failed save goes back to it. */
  const held = useRef<RuleMode | null>(null);
  /** Counts the saves, so only the newest one that fails changes what is shown. */
  const saves = useRef(0);

  useEffect(() => {
    let live = true;
    const strings = ensureStrings().finally(() => { if (live) setReady(true); });
    Promise.all([api.getRules(), strings,
      level === "entities" ? api.getEntityRule(ruleKey) : level === "devices" ? api.getDeviceRule(ruleKey) : Promise.resolve(null)])
      .then(([rules, , effective]) => {
        if (!live) return;
        held.current = rules.rules[level][ruleKey] ?? null;
        setOwn(held.current);
        setUnreadable(!!rules.unreadable);
        setInherited(effective?.inherited ?? null);
      })
      .catch((e) => {
        if (!live) return;
        setError(e instanceof Error ? e.message : t("rules.loadFailed"));
      });
    return () => { live = false; };
  }, [level, ruleKey]);

  async function change(mode: RuleMode | null) {
    const save = ++saves.current;
    setOwn(mode);
    setError(null);
    try {
      if (mode) await api.setRule(level, ruleKey, mode); else await api.removeRule(level, ruleKey);
      held.current = mode;
      announceRulesChanged("popover");
    } catch (e) {
      if (save !== saves.current) return;
      setOwn(held.current);
      setError(e instanceof Error ? e.message : t("rules.saveFailed"));
      // The save may have reached the server before its answer was lost.
      api.getRules().then((rules) => {
        if (save !== saves.current) return;
        held.current = rules.rules[level][ruleKey] ?? null;
        setOwn(held.current);
        setUnreadable(!!rules.unreadable);
        if (held.current === mode) announceRulesChanged("popover");
      }).catch(() => undefined);
    }
  }

  // The element covers the page, so there is a window to close from the start; its words follow with the strings.
  if (!ready) {
    return (
      <Modal titleId="phx-rule-title" onClose={onClose}>
        <h3 id="phx-rule-title" className="modal-title">{label}</h3>
        <div className="loading-wrap"><div className="spinner" aria-hidden="true" /></div>
      </Modal>
    );
  }
  return (
    <Modal titleId="phx-rule-title" onClose={onClose}>
      <ModalHeader id="phx-rule-title" title={t("rules.windowTitle", { name: label })} closeLabel={t("common.close")} onClose={onClose} />
      {error && <ErrorMsg msg={error} />}
      {/* Until the target's own rule is read, no control: Inherit would remove a rule never seen. */}
      {own === undefined ? (!error && <Loading />) : (
        <div className="rule-popover">
          {unreadable && <div className="banner banner-error" role="alert">{t("rules.unreadableBanner")}</div>}
          <RulesLockedContext.Provider value={unreadable}>
            <RuleSelector value={own ?? null} onChange={change} label={t("rules.ruleFor", { name: label })} />
          </RulesLockedContext.Provider>
          {inherited && <p className="rule-popover-inherit">{inheritedText(t, inherited, sourceName(inherited))}</p>}
          <p className="rule-popover-note">{t("rules.appliesToAll")}</p>
        </div>
      )}
    </Modal>
  );
}

class RulePopoverElement extends HTMLElement {
  private _root: Root | null = null;

  connectedCallback() {
    const level = parseButtonLevel(this.getAttribute("level"));
    const key = this.getAttribute("key") || "";
    const label = this.getAttribute("label") || key;
    if (!key) {
      this.remove();
      return;
    }
    // Transparent, so the shared .modal-backdrop shows the page behind it.
    this.style.cssText = "position:fixed; inset:0; z-index:2147483600; background:transparent;";
    this._applyTheme();
    ensurePhoenixFont(this.ownerDocument);
    const shadow = this.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = PANEL_CSS + THEMES_CSS;
    shadow.appendChild(style);
    const mount = document.createElement("div");
    mount.style.height = "100%";
    shadow.appendChild(mount);
    registerLanguageRoot(mount);
    this._root = createRoot(mount);
    this._root.render(
      <ErrorBoundary onClose={() => this._close()}>
        <RulePopoverApp level={level} ruleKey={key} label={label} onClose={() => this._close()} />
      </ErrorBoundary>,
    );
  }

  private _applyTheme() {
    let dark: boolean | undefined;
    try {
      dark = (document.querySelector("home-assistant") as any)?.hass?.themes?.darkMode;
    } catch {
      // Leave to prefers-color-scheme.
    }
    applyThemeClass(this, resolveThemeClass(dark));
  }

  private _close() {
    this._root?.unmount();
    this._root = null;
    this.remove();
  }

  disconnectedCallback() {
    this._root?.unmount();
    this._root = null;
  }
}

export function defineRulePopover() {
  if (!customElements.get(RULE_POPOVER_TAG)) customElements.define(RULE_POPOVER_TAG, RulePopoverElement);
}

defineRulePopover();
