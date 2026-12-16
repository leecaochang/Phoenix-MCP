/**
 * Icons for what a Health finding is about. Beside the summary's items and a shared cause's findings,
 * small ones: the integration's own brand image where Home Assistant has one, otherwise a Phoenix icon
 * for the kind of thing (an automation, a script, a backup, a dashboard). Beside the finding's name in
 * Finding Details, one sized to the name: Home Assistant's own icon for an entity, the brand for a
 * device or integration, else Home Assistant's icon for that kind of thing.
 */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { currentHass } from "../api";
import type { HealthFinding } from "../types";
import { Icon, type IconName } from "../ui/Icon";
import { brandIconUrl, brandsToken } from "../utils/brands";

interface RegistryEntry { platform?: string; device_id?: string | null }
type Registry = Record<string, RegistryEntry>;

/** What an icon shows: an integration's brand, with the Phoenix icon to use without one. */
export interface Subject { brand: string | null; icon: IconName }

const KIND_ICONS: Record<string, IconName> = {
  automation: "automation", script: "script", dashboard: "dashboard", access_key: "key", logger: "logs",
  statistic: "statistics", repair: "repair", device: "device", integration: "integration", entry: "integration",
  repository: "integration",
};

const devicePlatforms = new WeakMap<Registry, Map<string, string>>();

/** The integration behind a device: the platform of its first entity. */
function devicePlatform(entities: Registry, deviceId: string): string | null {
  let map = devicePlatforms.get(entities);
  if (!map) {
    map = new Map();
    for (const entry of Object.values(entities)) {
      if (entry.device_id && entry.platform && !map.has(entry.device_id)) map.set(entry.device_id, entry.platform);
    }
    devicePlatforms.set(entities, map);
  }
  return map.get(deviceId) ?? null;
}

/** The brand and fallback icon for a finding, from its kind, its object and Home Assistant's entity registry. */
export function subjectOf(finding: HealthFinding, entities: Registry | null): Subject {
  const kind = finding.object_kind;
  const id = finding.object_id;
  const params = finding.params ?? {};
  const named = (key: string) => (typeof params[key] === "string" && params[key] ? String(params[key]) : null);
  const domain = id.includes(".") ? id.split(".")[0] : "";
  if (kind === "system" && (id === "backup" || id === "backup_storage")) return { brand: null, icon: "backup" };
  // Home Assistant itself: its starts, crashes and configuration.
  if (kind === "system") return { brand: "homeassistant", icon: "health" };
  // A log comes from a logger named after its integration's module.
  if (kind === "logger") {
    const module = /^(?:homeassistant\.components|custom_components)\.([a-z0-9_]+)/.exec(id);
    return { brand: module ? module[1] : "homeassistant", icon: "logs" };
  }
  if (kind === "automation" || domain === "automation") return { brand: null, icon: "automation" };
  if (kind === "script" || domain === "script") return { brand: null, icon: "script" };
  if (kind === "integration") return { brand: id, icon: "integration" };
  if (kind === "entry" || kind === "repair") return { brand: named("domain"), icon: KIND_ICONS[kind] };
  if (kind === "device") return { brand: entities ? devicePlatform(entities, id) : null, icon: "device" };
  if (kind === "entity" || kind === "statistic") {
    return { brand: entities?.[id]?.platform ?? named("integration"), icon: KIND_ICONS[kind] ?? "entity" };
  }
  return { brand: null, icon: KIND_ICONS[kind] ?? "health" };
}

/** Home Assistant's entity registry as the frontend holds it, or null. */
export function entityRegistry(): Registry | null {
  const hass = currentHass() as { entities?: Registry } | null;
  return hass?.entities ?? null;
}

/** The distinct subjects of these findings, at most `most`, in order. */
export function subjectsOf(findings: HealthFinding[], most = 2): { key: string; subject: Subject; name: string }[] {
  const entities = entityRegistry();
  const seen = new Map<string, { key: string; subject: Subject; name: string }>();
  for (const finding of findings) {
    const subject = subjectOf(finding, entities);
    const key = subject.brand ? `brand:${subject.brand}` : `icon:${subject.icon}`;
    if (!seen.has(key)) seen.set(key, { key, subject, name: finding.name });
    if (seen.size >= most) break;
  }
  return [...seen.values()];
}

function useBrandsToken(): string | null {
  const [token, setToken] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    void brandsToken().then((value) => { if (live) setToken(value); });
    return () => { live = false; };
  }, []);
  return token;
}

/** A brand's image address for the theme the panel shows, null without one; `fail` drops it when it will not load. */
function useBrand(brand: string | null) {
  const token = useBrandsToken();
  const [failed, setFailed] = useState(false);
  const self = useRef<HTMLSpanElement | null>(null);
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const host = (self.current?.getRootNode() as ShadowRoot | Document | null) as { host?: Element } | null;
    const panel = host?.host;
    setDark(panel?.classList.contains("phx-theme-dark")
      || (!panel?.classList.contains("phx-theme-light") && !!window.matchMedia?.("(prefers-color-scheme: dark)").matches));
  }, []);
  return { self, url: brand && token && !failed ? brandIconUrl(brand, token, dark) : null, fail: () => setFailed(true) };
}

/** One subject's icon: its brand image while it loads, else the Phoenix icon. Decorative; the text names it. */
export function SubjectIcon({ subject, title }: { subject: Subject; title?: string }) {
  const { self, url, fail } = useBrand(subject.brand);
  return (
    <span ref={self} className="phx-subject-icon" title={title} aria-hidden="true">
      {url
        ? <img src={url} alt="" width={18} height={18} loading="lazy" onError={fail} />
        : <Icon name={subject.icon} size={16} />}
    </span>
  );
}

/** Home Assistant's icon for each kind of thing a finding can be about, for one with no icon of its own. */
const KIND_MDI: Record<string, string> = {
  entity: "mdi:shape", automation: "mdi:robot", script: "mdi:script-text", scene: "mdi:palette", group: "mdi:google-circles-communities",
  device: "mdi:devices", integration: "mdi:puzzle", entry: "mdi:puzzle", config_entry: "mdi:puzzle", app: "mdi:puzzle",
  dashboard: "mdi:view-dashboard", statistic: "mdi:chart-line", repair: "mdi:wrench", logger: "mdi:text-box-outline",
  user: "mdi:account", token: "mdi:key-variant", access_key: "mdi:key", guardrail: "mdi:shield-outline", voice_name: "mdi:account-voice", package: "mdi:package-variant",
  file: "mdi:file-document-outline", system: "mdi:home-assistant", repository: "mdi:source-repository",
  frontend_code: "mdi:web",
};

/** A Home Assistant element that takes its data as properties, which React would only set as attributes. */
function HaElement({ tag, props }: { tag: "ha-state-icon" | "ha-icon"; props: Record<string, unknown> }) {
  const self = useRef<HTMLElement | null>(null);
  useLayoutEffect(() => {
    if (self.current) Object.assign(self.current, props);
  });
  const Tag = tag as unknown as "span";
  return <Tag ref={self} />;
}

/**
 * The icon beside a finding's name in Finding Details, as large as the name: an entity's own icon as
 * Home Assistant draws it, a device's or integration's brand, else Home Assistant's icon for its kind.
 * Outside Home Assistant (no such elements), the Phoenix icon. Decorative; the name beside it says it.
 */
export function ItemIcon({ finding, entityId }: { finding: HealthFinding; entityId: string | null }) {
  const hass = currentHass() as { states?: Record<string, unknown> } | null;
  const stateObj = entityId ? hass?.states?.[entityId] : undefined;
  const subject = subjectOf(finding, entityRegistry());
  const { self, url, fail } = useBrand(stateObj ? null : subject.brand);
  const defined = (tag: string) => typeof customElements !== "undefined" && !!customElements.get(tag);
  const mdi = finding.object_kind === "system" && (finding.object_id === "backup" || finding.object_id === "backup_storage") ? "mdi:backup-restore"
    : KIND_MDI[finding.object_kind] ?? "mdi:alert-circle-outline";
  return (
    <span ref={self} className="phx-item-icon" aria-hidden="true">
      {stateObj && defined("ha-state-icon") ? <HaElement tag="ha-state-icon" props={{ hass, stateObj }} />
        : url ? <img src={url} alt="" loading="lazy" onError={fail} />
        : defined("ha-icon") ? <HaElement tag="ha-icon" props={{ icon: mdi }} />
        : <Icon name={subject.icon} size={20} />}
    </span>
  );
}

/**
 * The icons of what an item is about, side by side, at most two. The slot always keeps the width of
 * `most` icons, so the text beside it starts at the same place on every line, with fewer icons or none.
 */
export function SubjectIcons({ findings, most = 2 }: { findings: HealthFinding[]; most?: number }) {
  const subjects = subjectsOf(findings, most);
  return (
    <span className="phx-subject-icons" data-slots={most}>
      {subjects.map(({ key, subject, name }) => <SubjectIcon key={key} subject={subject} title={name} />)}
    </span>
  );
}
