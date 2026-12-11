import { describe, it, expect, vi, beforeEach } from "vitest";
import { api, setHass, ApiError, localizedApiMessage, agentCliChat } from "../api";
import { validApiResponse } from "../api_response";
import { primeTranslations, setLanguagePreference } from "../i18n";
import { __resetConnectionState, __setAwayGrace, homeAssistantReachable } from "../utils/connection";
import en from "../../custom_components/phoenix_mcp/catalogs/en.json";

function mockFetchResponse(status: number, body: unknown = {}) {
  return vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    statusText: "OK",
    json: () => Promise.resolve(body),
  });
}

beforeEach(() => {
  setHass({
    fetchWithAuth: (path: string, init?: RequestInit) => fetch(path, init),
  });
});

describe("api.listAccessKeys", () => {
  it("sends GET to /api/phoenix-mcp/admin/access-keys", async () => {
    const accessKeys = [{ id: "1", name: "test" }];
    globalThis.fetch = mockFetchResponse(200, accessKeys);

    const result = await api.listAccessKeys();
    expect(result).toEqual(accessKeys);
    expect(fetch).toHaveBeenCalledWith(
      "/api/phoenix-mcp/admin/access-keys",
      expect.objectContaining({ method: "GET" }),
    );
  });
});

describe("api.createAccessKey", () => {
  it("sends POST with JSON body", async () => {
    const created = { id: "1", name: "new", access_key: "phx_abc" };
    globalThis.fetch = mockFetchResponse(201, created);

    const result = await api.createAccessKey({ name: "new" });
    expect(result).toEqual(created);

    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/access-keys");
    expect(opts.method).toBe("POST");
    expect(JSON.parse(opts.body)).toEqual({ name: "new" });
  });
});

describe("api.patchAccessKey", () => {
  it("sends PATCH with correct URL and body", async () => {
    const updated = { id: "tok-1", name: "test", pass_through: true };
    globalThis.fetch = mockFetchResponse(200, updated);

    await api.patchAccessKey("tok-1", { pass_through: true, confirm_pass_through: true });

    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/access-keys/tok-1");
    expect(opts.method).toBe("PATCH");
    expect(JSON.parse(opts.body)).toEqual({ pass_through: true, confirm_pass_through: true });
  });
});

describe("api.revokeAccessKey", () => {
  it("sends DELETE to the correct URL", async () => {
    globalThis.fetch = mockFetchResponse(204);

    await api.revokeAccessKey("tok-1");
    expect(fetch).toHaveBeenCalledWith(
      "/api/phoenix-mcp/admin/access-keys/tok-1",
      expect.objectContaining({ method: "DELETE" }),
    );
  });
});

describe("api.wipe", () => {
  it("sends DELETE with confirm body", async () => {
    globalThis.fetch = mockFetchResponse(204);

    await api.wipe();

    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/wipe");
    expect(opts.method).toBe("DELETE");
    expect(JSON.parse(opts.body)).toEqual({ confirm: "WIPE" });
  });

  it("passes the selected scope flags alongside confirm", async () => {
    globalThis.fetch = mockFetchResponse(204);

    await api.wipe({ wipe_core: true, wipe_providers: false, wipe_rules: true });

    const [, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(JSON.parse(opts.body)).toEqual({
      confirm: "WIPE",
      wipe_core: true,
      wipe_providers: false,
      wipe_rules: true,
    });
  });
});

describe("api.getAudit", () => {
  it("builds query string from params", async () => {
    globalThis.fetch = mockFetchResponse(200, { entries: [], total: 0 });

    await api.getAudit({ limit: 50, outcome: "denied", access_key_id: "tok-1" });
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toContain("limit=50");
    expect(url).toContain("outcome=denied");
    expect(url).toContain("access_key_id=tok-1");
  });

  it("sends no query string when params are empty", async () => {
    globalThis.fetch = mockFetchResponse(200, { entries: [], total: 0 });

    await api.getAudit();
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/audit");
  });
});

describe("api.resolve", () => {
  it("encodes entity_id in the URL", async () => {
    globalThis.fetch = mockFetchResponse(200, { entity_id: "light.kitchen", effective: "WRITE" });

    await api.resolve("tok-1", "light.kitchen");
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/access-keys/tok-1/resolve/light.kitchen");
  });
});

describe("api.getAccessKeyConnection", () => {
  it("GETs the connection endpoint for the access key", async () => {
    globalThis.fetch = mockFetchResponse(200, { last_used_at: null, request_count: 0 });
    await api.getAccessKeyConnection("tok-1");
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/access-keys/tok-1/connection");
    expect(opts.method).toBe("GET");
  });
});

describe("api entity hints", () => {
  it("getEntityHints GETs the global hints map", async () => {
    globalThis.fetch = mockFetchResponse(200, { entity_hints: {} });
    await api.getEntityHints();
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/entity-hints");
    expect(opts.method).toBe("GET");
  });

  it("setEntityHint PUTs the hint for an encoded entity id", async () => {
    globalThis.fetch = mockFetchResponse(200, { entity_hints: { "light.a": "note" } });
    await api.setEntityHint("light.a", "note");
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/entity-hints/light.a");
    expect(opts.method).toBe("PUT");
    expect(JSON.parse(opts.body)).toEqual({ hint: "note" });
  });
});

describe("api guardrail endpoints", () => {
  it("getRules reads every rule", async () => {
    const body = { rules: { entities: {}, devices: {}, areas: {}, integrations: {}, domains: { lock: "confirm" } }, unreadable: null, integration_names: {} };
    globalThis.fetch = mockFetchResponse(200, body);
    const result = await api.getRules();
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/rules");
    expect(opts.method).toBe("GET");
    expect(result.rules.domains.lock).toBe("confirm");
  });

  it("setRule sends PUT with the mode to the level and key", async () => {
    globalThis.fetch = mockFetchResponse(200, { level: "areas", key: "kitchen", mode: "read_only" });
    await api.setRule("areas", "kitchen", "read_only");
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/rules/areas/kitchen");
    expect(opts.method).toBe("PUT");
    expect(JSON.parse(opts.body)).toEqual({ mode: "read_only" });
  });

  it("removeRule sends DELETE and encodes the key", async () => {
    globalThis.fetch = mockFetchResponse(200, { level: "devices", key: "a/b c", mode: null });
    await api.removeRule("devices", "a/b c");
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/rules/devices/a%2Fb%20c");
    expect(opts.method).toBe("DELETE");
  });

  it("clearRules sends DELETE to the list", async () => {
    globalThis.fetch = mockFetchResponse(200, { rules: { entities: {}, devices: {}, areas: {}, integrations: {}, domains: {} }, unreadable: null });
    await api.clearRules();
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/rules");
    expect(opts.method).toBe("DELETE");
  });

  it("getEntityRule and getDeviceRule ask for the effective rule by query", async () => {
    globalThis.fetch = mockFetchResponse(200, { entity_id: "light.a", mode: "allow", level: null, key: null, inherited: { mode: "allow", level: null, key: null } });
    await api.getEntityRule("light.a");
    let [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/rules-effective?entity_id=light.a");
    expect(opts.method).toBe("GET");

    globalThis.fetch = mockFetchResponse(200, { device_id: "d&1", mode: "hide", level: "devices", key: "d&1", inherited: { mode: "allow", level: null, key: null } });
    await api.getDeviceRule("d&1");
    [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/rules-effective?device_id=d%261");
    expect(opts.method).toBe("GET");
  });
});

describe("api.patchSettings", () => {
  it("sends PATCH with partial settings", async () => {
    const updated = { kill_switch: true };
    globalThis.fetch = mockFetchResponse(200, updated);

    await api.patchSettings({ kill_switch: true });

    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/settings");
    expect(opts.method).toBe("PATCH");
    expect(JSON.parse(opts.body)).toEqual({ kill_switch: true });
  });

  it("binds and unbinds the Assist access key", async () => {
    globalThis.fetch = mockFetchResponse(200, { kill_switch: false, assist_bound_access_key_id: "tok-1" });
    await api.patchSettings({ assist_bound_access_key_id: "tok-1" });
    let [, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(JSON.parse(opts.body)).toEqual({ assist_bound_access_key_id: "tok-1" });

    globalThis.fetch = mockFetchResponse(200, { kill_switch: false, assist_bound_access_key_id: null });
    await api.patchSettings({ assist_bound_access_key_id: null });
    [, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(JSON.parse(opts.body)).toEqual({ assist_bound_access_key_id: null });
  });

  it("patches voice-agent config fields", async () => {
    globalThis.fetch = mockFetchResponse(200, { kill_switch: false });
    await api.patchSettings({ voice_agent_enabled: true, voice_agent_provider_id: "i1" });
    const [, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(JSON.parse(opts.body)).toEqual({ voice_agent_enabled: true, voice_agent_provider_id: "i1" });
  });

  it("patches AI Task config fields", async () => {
    globalThis.fetch = mockFetchResponse(200, { kill_switch: false });
    await api.patchSettings({ ai_task_enabled: true, ai_task_provider_id: "i1" });
    const [, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(JSON.parse(opts.body)).toEqual({ ai_task_enabled: true, ai_task_provider_id: "i1" });
  });
});

describe("api voice-agent Assist pipeline", () => {
  it("POSTs the preferred flag to create the pipeline", async () => {
    globalThis.fetch = mockFetchResponse(200, { pipeline_id: "pl1", name: "Phoenix MCP", preferred: true });
    const r = await api.createVoiceAgentPipeline(true);
    expect(r.pipeline_id).toBe("pl1");
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/voice_agent/pipeline");
    expect(opts.method).toBe("POST");
    expect(JSON.parse(opts.body)).toEqual({ preferred: true });
  });

  it("DELETEs the pipeline endpoint", async () => {
    globalThis.fetch = mockFetchResponse(200, { ok: true });
    await api.deleteVoiceAgentPipeline();
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/voice_agent/pipeline");
    expect(opts.method).toBe("DELETE");
  });
});

describe("api AI Task preferred entity", () => {
  it("GET/POST/DELETE hit the ai_task/preferred endpoint", async () => {
    globalThis.fetch = mockFetchResponse(200, { supported: true, is_preferred: false });
    await api.getAiTaskPreferred();
    let [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/ai_task/preferred");
    expect(opts.method).toBe("GET");

    globalThis.fetch = mockFetchResponse(200, { supported: true, is_preferred: true });
    await api.setAiTaskPreferred();
    [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/ai_task/preferred");
    expect(opts.method).toBe("POST");

    globalThis.fetch = mockFetchResponse(200, { supported: true, is_preferred: false });
    await api.clearAiTaskPreferred();
    [, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(opts.method).toBe("DELETE");
  });
});

describe("error handling", () => {
  it("throws ApiError on non-ok responses", async () => {
    globalThis.fetch = mockFetchResponse(403, { error: "forbidden", message: "Access denied." });

    await expect(api.listAccessKeys()).rejects.toThrow(ApiError);
    try {
      await api.listAccessKeys();
    } catch (e) {
      expect((e as ApiError).status).toBe(403);
      expect((e as ApiError).code).toBe("forbidden");
    }
  });

  it("localizes a backend error when it supplies a message key", async () => {
    primeTranslations({ adminError: { providerAlreadyConfigured: "此提供商账户已配置。" } });
    globalThis.fetch = mockFetchResponse(409, {
      error: "already_exists",
      message: "This provider account is already configured.",
      message_key: "adminError.providerAlreadyConfigured",
    });

    try {
      await expect(api.createAgentCliProvider("ollama", {
        base_url: "http://localhost:11434",
      })).rejects.toThrow("此提供商账户已配置。");
    } finally {
      primeTranslations(en.panel);
    }
  });

  it("localizes keyed messages returned inside successful response bodies", () => {
    primeTranslations({ adminError: { providerApiKeyRequired: "请输入 API 密钥。" } });
    try {
      expect(localizedApiMessage(
        "Enter your API key.",
        "adminError.providerApiKeyRequired",
      )).toBe("请输入 API 密钥。");
    } finally {
      primeTranslations(en.panel);
    }
  });
});

describe("Home Assistant authentication", () => {
  it("delegates authenticated requests to Home Assistant", async () => {
    const fetchWithAuth = vi.fn((path: string, init?: RequestInit) => fetch(path, init));
    const refreshAccessToken = vi.fn();
    setHass({ fetchWithAuth, auth: { refreshAccessToken } });
    globalThis.fetch = mockFetchResponse(200, []);

    await api.listAccessKeys();
    expect(fetchWithAuth).toHaveBeenCalledWith(
      "/api/phoenix-mcp/admin/access-keys",
      expect.objectContaining({ method: "GET" }),
    );
    expect(refreshAccessToken).not.toHaveBeenCalled();
  });

  it("does not probe an admin endpoint when no HA session is available", async () => {
    setHass(null);
    globalThis.fetch = mockFetchResponse(200, []);

    await expect(api.listAccessKeys()).rejects.toThrow(ApiError);
    expect(fetch).not.toHaveBeenCalled();
  });
});

describe("api.getEntityTree", () => {
  it("adds force_reload query param when requested", async () => {
    globalThis.fetch = mockFetchResponse(200, {});

    await api.getEntityTree(true);
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/entities?force_reload=1");
  });

  it("omits force_reload by default", async () => {
    globalThis.fetch = mockFetchResponse(200, {});

    await api.getEntityTree();
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/entities");
  });
});

describe("api version history", () => {
  it("listVersions builds the recent-feed query", async () => {
    globalThis.fetch = mockFetchResponse(200, { versions: [], total: 0 });
    await api.listVersions({ limit: 100 });
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/versions?limit=100");
    expect(opts.method).toBe("GET");
  });

  it("listVersions scopes to a resource", async () => {
    globalThis.fetch = mockFetchResponse(200, { versions: [], total: 0 });
    await api.listVersions({ resource_type: "automation", resource_id: "phx_x" });
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/versions?resource_type=automation&resource_id=phx_x");
  });

  it("getVersion fetches a single record", async () => {
    globalThis.fetch = mockFetchResponse(200, { id: "v1", resource_type: "automation", resource_id: "a", action: "edit", timestamp: "2026-12-01T00:00:00+00:00" });
    await api.getVersion("v1");
    const [url] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/versions/v1");
  });

  it("restoreVersion POSTs to the restore path", async () => {
    globalThis.fetch = mockFetchResponse(200, { restored: true });
    await api.restoreVersion("v1");
    const [url, opts] = (fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe("/api/phoenix-mcp/admin/versions/v1/restore");
    expect(opts.method).toBe("POST");
  });
});


it("sends the current panel language with chat using live HA authentication", async () => {
  const fetchWithAuth = vi.fn().mockResolvedValue({
    ok: true, body: { getReader: () => ({ read: async () => ({ done: true }) }) },
  });
  setLanguagePreference("auto");
  setHass({ language: "fr", fetchWithAuth });
  const body = { access_key_id: "t", instance_id: "i", messages: [], user: "hello" };
  await agentCliChat(body, vi.fn());
  expect(fetchWithAuth).toHaveBeenCalledTimes(1);
  expect(JSON.parse(fetchWithAuth.mock.calls[0][1].body)).toEqual({ ...body, language: "fr" });
  setLanguagePreference("en");
  await agentCliChat(body, vi.fn());
  expect(JSON.parse(fetchWithAuth.mock.calls[1][1].body).language).toBe("en");
  setLanguagePreference("auto");
});

it.each([
  // Command routing reads these, though the panel has no catalog for them.
  ["auto", "pt-BR", "pt-BR"], ["auto", "cs", "cs"], ["auto", "nn", "nn"],
  ["auto", "es-419", "es"], ["auto", "zh-HK", "zh-Hant"], ["auto", "no", "nb"], ["auto", undefined, "en"],
  // A chosen panel language wins over the profile's.
  ["en", "pt-BR", "en"], ["de", "cs", "de"],
])("with the panel set to %s, a chat message from a %s profile is sent as %s", async (preference, language, sent) => {
  const fetchWithAuth = vi.fn().mockResolvedValue({
    ok: true, body: { getReader: () => ({ read: async () => ({ done: true }) }) },
  });
  setLanguagePreference(preference);
  setHass({ language, fetchWithAuth });
  await agentCliChat({ access_key_id: "t", instance_id: "i", messages: [], user: "Acende a luz da cozinha" }, vi.fn());
  expect(JSON.parse(fetchWithAuth.mock.calls[0][1].body).language).toBe(sent);
  setLanguagePreference("auto");
});

describe("api.previewCommandRoute", () => {
  it.each(["en", "zh-Hans", "es"])("sends the chosen %s preview language without execution flags", async language => {
    globalThis.fetch = mockFetchResponse(200, { executed: false });
    await api.previewCommandRoute("t", "打开台灯", true, true, language);
    expect(fetch).toHaveBeenCalledWith("/api/phoenix-mcp/admin/command-routing/preview", expect.objectContaining({
      method: "POST",
      body: JSON.stringify({ access_key_id: "t", sentence: "打开台灯", language, decision: true, targets: true }),
    }));
  });
});


it("serializes permission edits per access key and continues after a failed edit", async () => {
  let first!: (response: unknown) => void;
  const requests = vi.fn().mockImplementationOnce(() => new Promise((resolve) => { first = resolve; }))
    .mockResolvedValue({ ok: true, status: 200, json: async () => ({ entities: { "light.second": {} } }) });
  setHass({ user: { id: "admin" }, fetchWithAuth: requests });
  const a = api.patchEntityPermission("queue-access-key", "light.first", { state: "GREEN" });
  const b = api.patchEntityPermission("queue-access-key", "light.second", { state: "YELLOW" });
  await vi.waitFor(() => expect(requests).toHaveBeenCalledOnce());
  first({ ok: false, status: 409, json: async () => ({ error: "conflict", message: "Conflict" }) });
  await expect(a).rejects.toThrow("Conflict");
  await expect(b).resolves.toMatchObject({ entities: { "light.second": {} } });
  expect(requests).toHaveBeenCalledTimes(2);
});

it("does not dispatch a queued permission edit under a different HA user", async () => {
  let first!: (response: unknown) => void;
  const requests = vi.fn(() => new Promise((resolve) => { first = resolve; }));
  setHass({ user: { id: "first" }, fetchWithAuth: requests });
  const a = api.patchDomainPermission("identity-access-key", "light", { state: "GREEN" });
  const b = api.patchDomainPermission("identity-access-key", "sensor", { state: "YELLOW" });
  const refusal = expect(b).rejects.toMatchObject({ status: 401 });
  await vi.waitFor(() => expect(requests).toHaveBeenCalledOnce());
  setHass({ user: { id: "second" }, fetchWithAuth: requests });
  first({ ok: true, status: 200, json: async () => ({}) });
  await a; await refusal;
  expect(requests).toHaveBeenCalledOnce();
});

it.each([null, 42, "unexpected", { error: "parse_error" }, [null]])("refuses malformed access-key-list success data: %j", async (body) => {
  globalThis.fetch = mockFetchResponse(200, body);
  await expect(api.listAccessKeys()).rejects.toMatchObject({ status: 502, code: "invalid_response" });
});

it("refuses a successful response whose JSON cannot be parsed", async () => {
  globalThis.fetch = vi.fn().mockResolvedValue({ ok: true, status: 200, json: () => Promise.reject(new SyntaxError("private content")) });
  await expect(api.listAccessKeys()).rejects.toMatchObject({ status: 502, code: "invalid_response" });
});

it("refuses malformed approval rows before the review view consumes them", async () => {
  globalThis.fetch = mockFetchResponse(200, { approvals: [{ id: "review", args: {}, diff: null }], total: 1 });
  await expect(api.listApprovals()).rejects.toMatchObject({ status: 502, code: "invalid_response" });
});

const proxyPage = (status: number) =>
  vi.fn().mockResolvedValue({ ok: false, status, statusText: "Gateway failure", json: async () => { throw new SyntaxError(); } });

it.each([502, 503, 504])("reads a proxy's HTTP %s page as Home Assistant being away", async status => {
  __resetConnectionState();
  __setAwayGrace(0);
  globalThis.fetch = proxyPage(status);
  await expect(api.listAccessKeys()).rejects.toMatchObject({ status: 0, code: "unreachable" });
  expect(homeAssistantReachable()).toBe(false);
  // A second proxy page does not bring it back; an answer from Home Assistant does.
  await expect(agentCliChat({ access_key_id: "a", instance_id: "i", messages: [] }, () => {})).rejects.toMatchObject({ code: "unreachable" });
  expect(homeAssistantReachable()).toBe(false);
  globalThis.fetch = mockFetchResponse(503, { error: "service_unavailable", message: "Phoenix MCP is stopped by the kill switch." });
  await expect(api.listAccessKeys()).rejects.toMatchObject({ status: 503, code: "service_unavailable" });
  expect(homeAssistantReachable()).toBe(true);
  __setAwayGrace();
  __resetConnectionState();
});

it.each([401, 404, 413, 500])("preserves HTTP %s for a non-JSON error", async status => {
  globalThis.fetch = vi.fn().mockResolvedValue({ ok: false, status, statusText: "Gateway failure", json: async () => { throw new SyntaxError(); } });
  // The status survives; the proxy's English reason phrase does not reach the panel.
  const error = (await api.listAccessKeys().catch((e: unknown) => e)) as { status: number; code: string; message: string };
  expect(error).toMatchObject({ status, code: "parse_error" });
  expect(error.message).not.toContain("Gateway failure");
});

it("reports an unreachable server in the panel's words, not the browser's", async () => {
  globalThis.fetch = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
  const error = (await api.listAccessKeys().catch((e: unknown) => e)) as { status: number; code: string; message: string };
  expect(error).toMatchObject({ status: 0, code: "unreachable" });
  expect(error.message).not.toContain("Failed to fetch");
});

it("sends changes to one guardrail in the order they were chosen, without holding up another's", async () => {
  const waiting: ((response: unknown) => void)[] = [];
  const requests = vi.fn((_url: string, _init: RequestInit) => new Promise((resolve) => { waiting.push(resolve); }));
  setHass({ user: { id: "admin" }, fetchWithAuth: requests });
  const ok = { ok: true, status: 200, json: async () => ({ level: "domains", key: "lock", mode: null }) };
  const first = api.setRule("domains", "lock", "allow");
  const second = api.removeRule("domains", "lock");
  const other = api.setRule("domains", "fan", "hide");
  await vi.waitFor(() => expect(requests).toHaveBeenCalledTimes(2));
  expect(requests.mock.calls.map(([url, init]) => `${init.method} ${url.split("/rules/")[1]}`)).toEqual(["PUT domains/lock", "PUT domains/fan"]);
  waiting.splice(0).forEach((answer) => answer(ok));
  await vi.waitFor(() => expect(requests).toHaveBeenCalledTimes(3));
  expect(requests.mock.calls[2][1].method).toBe("DELETE");
  waiting.splice(0).forEach((answer) => answer(ok));
  await Promise.all([first, second, other]);
});

it("accepts the access key audit endpoint's list envelope", async () => {
  globalThis.fetch = mockFetchResponse(200, [{ request_id: "request" }]);
  expect(await api.getAccessKeyAudit("access_key")).toEqual([{ request_id: "request" }]);
});


it.each([["Forbidden"], [""]])("says why a chat turn was refused by its status when a proxy answers with a page (reason phrase %j)", async (statusText) => {
  globalThis.fetch = vi.fn(async () => new Response("<html>no</html>", { status: 403, statusText })) as unknown as typeof fetch;
  const body = { access_key_id: "a", instance_id: "i", messages: [] };
  const answer = "The server answered with HTTP 403. Refresh and try again.";
  await expect(agentCliChat(body, () => {})).rejects.toMatchObject({ status: 403, message: answer });
  // A JSON refusal without a message reads the same way, from either request path.
  globalThis.fetch = vi.fn(async () => new Response("{}", { status: 403, statusText })) as unknown as typeof fetch;
  await expect(agentCliChat(body, () => {})).rejects.toMatchObject({ message: answer });
  await expect(api.listAccessKeys()).rejects.toMatchObject({ message: answer });
});

it("keeps Phoenix's own words for a refused chat turn", async () => {
  globalThis.fetch = mockFetchResponse(403, { error: "kill_switch", message: "Stopped.", message_key: "common.noSession" });
  await expect(agentCliChat({ access_key_id: "a", instance_id: "i", messages: [] }, () => {}))
    .rejects.toMatchObject({ code: "kill_switch", message: localizedApiMessage("Stopped.", "common.noSession") });
});

// One whole answer per route as the server sends it, and what the panel reads from each without asking first.
const ENVELOPES: [string, string, Record<string, unknown>, string[]][] = [
  ["GET", "/agentcli/providers", { instances: [{ id: "a", kind: "openai" }], provider_types: [{ kind: "openai" }] }, ["instances", "provider_types"]],
  ["GET", "/agentcli/providers?purpose=decision", { instances: [], provider_types: [] }, ["instances", "provider_types"]],
  ["GET", "/agentcli/providers/a/models", { models: [] }, ["models"]],
  ["GET", "/agentcli/providers/a/models?purpose=image", { models: ["m"] }, ["models"]],
  ["POST", "/approvals/batch/approve", { applied: [], failed: { approval_id: "p1", status: 409 }, remaining: ["p2"] }, ["applied", "remaining"]],
  ["POST", "/approvals/batch/approve", { applied: [{ approval_id: "p1" }], failed: null, remaining: [], failures: [] }, ["applied", "remaining"]],
  // Saved before the optional fields existed: no app, plan or approval time.
  ["GET", "/approvals/p1", { id: "p1", status: "pending", args: {}, diff: {} }, ["id", "status", "args", "diff"]],
  ["GET", "/versions/v1", { id: "v1", resource_type: "automation", resource_id: "a", action: "create", before: null, after: {},
    timestamp: "2026-12-01T00:00:00+00:00" }, ["id", "resource_type", "resource_id", "action", "timestamp"]],
  ["GET", "/rules", { rules: { domains: {}, integrations: {}, areas: {}, devices: {}, entities: {} }, unreadable: null,
    integration_names: {}, area_names: {} }, ["rules", "integration_names"]],
  ["DELETE", "/rules", { rules: { domains: {}, integrations: {}, areas: {}, devices: {}, entities: {} }, unreadable: null }, ["rules"]],
  // A home never scanned, then a scan from before the review's language was kept.
  ["GET", "/health/report?language=en", { scan: null, findings: [], resolved: [], failure: null, settings: {} }, ["scan", "findings", "resolved"]],
  ["GET", "/health/report?language=en", { scan: { id: "s" }, findings: [{ ref: "a" }], resolved: [{ ref: "b" }], settings: {} }, ["scan", "findings", "resolved"]],
  ["GET", "/health/settings", { sections: {} }, ["sections"]],
  ["PUT", "/health/settings", { sections: { outside: true } }, ["sections"]],
  ["GET", "/health/exclusions", { areas: [], labels: [], integrations: [], devices: [], entities: [] }, ["areas", "labels", "integrations", "devices", "entities"]],
  ["GET", "/health/findings/a/series", { ref: "a", points: [], projection: [] }, ["points", "projection"]],
  ["GET", "/oauth/summary", { keys: {}, kill_switch: false }, ["keys"]],
  ["GET", "/settings", { kill_switch: false }, ["kill_switch"]],
  ["PATCH", "/settings", { kill_switch: true, debug_capture_all: false }, ["kill_switch"]],
];

it.each(ENVELOPES)("%s %s takes a whole answer and refuses one missing a field the panel reads", (method, path, body, required) => {
  expect(validApiResponse(path, method, body)).toBe(true);
  expect(validApiResponse(path, method, {})).toBe(false);
  for (const field of required) {
    const { [field]: _missing, ...rest } = body;
    expect(validApiResponse(path, method, rest), `without ${field}`).toBe(false);
  }
});

it.each([
  ["DELETE", "/health/report", { cleared: true }],
  ["POST", "/versions/v1/restore", { restored: true }],
  ["DELETE", "/approvals/p1", { id: "p1" }],
  ["POST", "/agentcli/providers", { instance: null }],
  ["DELETE", "/agentcli/providers/a", { deleted: "a" }],
])("%s %s keeps its own answer, not its GET's", (method, path, body) => {
  expect(validApiResponse(path, method, body)).toBe(true);
});
