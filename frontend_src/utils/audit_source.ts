import { foldForSearch, t } from "../i18n";

const SOURCE_LABEL_KEYS: Record<string, string> = {
  agentcli: "agentchat.title",
  assist: "settings.assistCard",
  voice: "settings.voiceCard",
  ai_task: "settings.aiTaskCard",
  home_companion: "personas.home_companion.label",
  health: "conversations.source.health",
};

// Image Generation and Decisions record under the stored `ai_task` source too; their method names them.
const AI_TASK_METHOD_LABEL_KEYS: Record<string, string> = {
  "ai_task/generate_image": "settings.aiImageCard",
  "ai_task/evaluate": "settings.aiDecisionsHeading",
};

/** Present internal request surfaces by their operator-facing product names; `method` tells AI Task entities apart. */
export function auditSourceLabel(source: string, method?: string): string {
  const key = (source === "ai_task" && method ? AI_TASK_METHOD_LABEL_KEYS[method] : undefined) ?? SOURCE_LABEL_KEYS[source];
  return key ? t(key) : source;
}

export function isNamedAuditSource(source: string): boolean {
  return source in SOURCE_LABEL_KEYS;
}

/**
 * The stored source a typed friendly name means, with the method of a surface only its method names.
 * Network addresses and ambiguous text pass through unchanged.
 */
export function auditSourceFilter(value: string): { source: string; method?: string } {
  const query = foldForSearch(value.trim());
  if (!query) return { source: value };
  const matches = [
    ...Object.entries(SOURCE_LABEL_KEYS).map(([source, key]) => ({ key, found: { source } })),
    ...Object.entries(AI_TASK_METHOD_LABEL_KEYS).map(([method, key]) => ({ key, found: { source: "ai_task", method } })),
  ].filter(({ key }) => foldForSearch(t(key)).includes(query));
  return matches.length === 1 ? matches[0].found : { source: value };
}

/**
 * The audit query for the Source and Action filters. A source named by its method takes the one
 * method the server matches, so an Action that method does not contain can match nothing.
 */
export function auditSourceQuery(source: string, method: string): { ip?: string; method?: string } {
  const named = source ? auditSourceFilter(source) : null;
  if (!named?.method) return { ip: named?.source || undefined, method: method || undefined };
  return named.method.includes(method.toLowerCase())
    ? { ip: named.source, method: named.method } : { ip: source, method };
}
