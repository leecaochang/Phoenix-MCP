/** Validate response envelopes before malformed data reaches rendering state. */
function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function records(value: unknown): value is Record<string, unknown>[] {
  return Array.isArray(value) && value.every(object);
}

const RULE_LEVELS = ["entities", "devices", "areas", "integrations", "domains"];
const EXCLUSION_KINDS = ["areas", "labels", "integrations", "devices", "entities"];

/**
 * What the panel reads from an answer without asking first, by route: an answer without it would fail while
 * a view draws. Only fields the server has always sent belong here, so an older stored record still passes.
 */
const REQUIRED: { route: RegExp; methods: string[]; valid: (value: Record<string, unknown>) => boolean }[] = [
  { route: /^\/agentcli\/providers$/, methods: ["GET"], valid: (v) => records(v.instances) && records(v.provider_types) },
  { route: /^\/agentcli\/providers\/[^/]+\/models$/, methods: ["GET"], valid: (v) => Array.isArray(v.models) },
  { route: /^\/approvals\/batch\/approve$/, methods: ["POST"], valid: (v) => records(v.applied) && Array.isArray(v.remaining) },
  { route: /^\/approvals\/[^/]+$/, methods: ["GET"], valid: (v) => approval(v) && typeof v.status === "string" },
  { route: /^\/versions\/[^/]+$/, methods: ["GET"], valid: (v) =>
    ["id", "resource_type", "resource_id", "action", "timestamp"].every((field) => typeof v[field] === "string") },
  { route: /^\/rules$/, methods: ["GET"], valid: (v) => ruleTable(v.rules) && object(v.integration_names) },
  { route: /^\/rules$/, methods: ["DELETE"], valid: (v) => ruleTable(v.rules) },
  { route: /^\/health\/report$/, methods: ["GET"], valid: (v) =>
    (v.scan === null || object(v.scan)) && records(v.findings) && records(v.resolved) },
  { route: /^\/health\/settings$/, methods: ["GET", "PUT"], valid: (v) => object(v.sections) },
  { route: /^\/health\/exclusions$/, methods: ["GET", "PUT"], valid: (v) => EXCLUSION_KINDS.every((kind) => Array.isArray(v[kind])) },
  { route: /^\/health\/findings\/[^/]+\/series$/, methods: ["GET"], valid: (v) => records(v.points) && records(v.projection) },
  { route: /^\/oauth\/summary$/, methods: ["GET"], valid: (v) => object(v.keys) },
  { route: /^\/settings$/, methods: ["GET", "PATCH"], valid: (v) => typeof v.kill_switch === "boolean" },
];

function approval(value: Record<string, unknown>): boolean {
  return typeof value.id === "string" && object(value.args) && object(value.diff);
}

function ruleTable(value: unknown): boolean {
  return object(value) && RULE_LEVELS.every((level) => object(value[level]));
}

/** Unknown optional fields remain compatible with newer server revisions. */
export function validApiResponse(path: string, method: string, value: unknown): boolean {
  const route = path.split("?")[0];
  if (route === "/access-keys" && method === "GET" || route === "/access-keys/archived" && method === "GET") {
    return records(value) && value.every(row => typeof row.id === "string" && typeof row.name === "string");
  }
  if (method === "GET" && /^\/access-keys\/[^/]+\/audit$/.test(route)) return records(value);
  if (!object(value)) return false;
  if (!REQUIRED.every((rule) => !rule.methods.includes(method) || !rule.route.test(route) || rule.valid(value))) return false;
  if (route.startsWith("/attention/") && method === "POST") return value.reviewed === true;
  if (route === "/attention" && method === "GET") {
    return records(value.items) && value.items.every(row => typeof row.id === "string"
      && ["agent", "calendar", "rules_unreadable", "calendar_storage", "audit_storage"].includes(row.kind as string)
      && (row.kind !== "agent" && row.kind !== "calendar" ||
        typeof row.tool === "string" && typeof row.access_key_name === "string"
        && typeof row.started_at === "string" && typeof row.dispatch_result === "string"));
  }
  const field = route === "/approvals" ? "approvals" : route === "/audit" ? "entries"
    : route === "/versions" ? "versions" : null;
  if (field) {
    if (!records(value[field])) return false;
    if (!Number.isSafeInteger(value.total) || (value.total as number) < 0) return false;
    if (field === "approvals" && !value[field].every(approval)) return false;
  }
  if (route === "/conversations" && method === "GET") {
    const summary = (row: Record<string, unknown>) => typeof row.id === "string" && typeof row.excerpt === "string"
      && typeof row.started_at === "string" && typeof row.updated_at === "string"
      && typeof row.source === "string" && typeof row.status === "string"
      && typeof row.execution_status === "string" && typeof row.coverage === "string"
      && typeof row.tool_count === "number" && typeof row.change_count === "number"
      && Array.isArray(row.omissions) && row.omissions.every(v => typeof v === "string");
    return records(value.entries) && Number.isSafeInteger(value.total) && (value.total as number) >= 0
      && typeof value.enabled === "boolean" && typeof value.available === "boolean"
      && value.entries.every(row => summary(row) && (row.turns === undefined || records(row.turns) && row.turns.every(summary)));
  }
  if (route.startsWith("/conversations/") && method === "GET") {
    return typeof value.id === "string" && typeof value.response_status === "string" && object(value.metadata)
      && Array.isArray(value.omissions) && value.omissions.every(v => typeof v === "string")
      && records(value.events) && value.events.every(row => typeof row.kind === "string" && typeof row.timestamp === "string");
  }
  if (route === "/settings") {
    for (const key of ["kill_switch", "disable_all_logging", "log_allowed", "log_denied", "access_key_presets_enabled", "rule_buttons_enabled", "hide_empty_my_workspace", "agentcli_global", "conversation_log_enabled"]) {
      if (key in value && typeof value[key] !== "boolean") return false;
    }
  }
  return true;
}
