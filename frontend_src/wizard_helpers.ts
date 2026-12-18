// Pure helpers for the onboarding wizard, kept here so they can be unit-tested
// without rendering React components.
import type { EntityTree, PermissionTree } from "./types";
import { t } from "./i18n";

// The Phoenix MCP endpoint, built from the origin the admin is currently browsing.
export function buildMcpUrl(origin: string): string {
  return `${origin.replace(/\/+$/, "")}/api/phoenix-mcp`;
}

// The unauthenticated Agent Skill guide endpoint.
export const SKILL_PATH = "/api/phoenix-mcp/skill";

// Derive the skill guide URL from the (possibly admin-edited) MCP URL so both
// point at the same host the agent will reach. Falls back to appending the path
// if the MCP URL was changed to something that does not end in the MCP path.
export function skillUrlFromMcp(mcpUrl: string): string {
  return mcpUrl.replace(/\/api\/phoenix-mcp\/?$/, "") + SKILL_PATH;
}

// The per-access-key MCP server name used in agent configs. Derived from the access key
// name so each access key gets a DISTINCT client entry: configure one entry per
// access key once, then switch access keys by toggling which entry is enabled in the
// client. Access key names match ^[A-Za-z0-9_-]{3,32}$ (backend ACCESS_KEY_NAME_REGEX)
// and the backend rejects two access keys whose lowercased name slugs collide, so
// this derivation is unique across access keys without extra sanitization.
/**
 * `base`, or the first `base_N` no existing key uses, compared as the server
 * compares names (case and hyphens ignored). The wizard's suggested name is the
 * same every run, so a second run would otherwise be refused as taken.
 */
export function freeAccessKeyName(base: string, existing: readonly string[]): string {
  const slug = (name: string) => name.toLowerCase().replace(/-/g, "_");
  const taken = new Set(existing.map(slug));
  if (!taken.has(slug(base))) return base;
  for (let n = 2; ; n++) {
    const candidate = `${base}_${n}`;
    if (!taken.has(slug(candidate))) return candidate;
  }
}

export function mcpServerName(accessKeyName: string): string {
  return "phx-" + accessKeyName.toLowerCase().replace(/_/g, "-");
}

// The env var Codex's config.toml reads the access key from. Must also be unique
// per access key: two [mcp_servers.*] tables sharing one env var would collide.
// The PHOENIX_ACCESS_KEY_ prefix keeps it a valid identifier for any access key name.
export function codexAccessKeyEnv(accessKeyName: string): string {
  return "PHOENIX_ACCESS_KEY_" + accessKeyName.toUpperCase().replace(/-/g, "_");
}

// Harness accepts at most 32 characters. The backend's unique access key slug fits
// without truncation; omit the optional phx- prefix for this client only.
export function harnessServerName(accessKeyName: string): string {
  return mcpServerName(accessKeyName).slice(4);
}

// Editable URLs can contain shell metacharacters. Keep ordinary URLs readable
// and quote everything else without allowing shell expansion.
function shellArg(value: string): string {
  return /^[A-Za-z0-9_/:.,@%+=-]+$/.test(value)
    ? value
    : `'${value.replace(/'/g, "'\\''")}'`;
}

// The `claude mcp add` command. Phoenix MCP authenticates via
// `Authorization: Bearer phx_<access_key>` (NOT X-API-Key, NOT OAuth) and the
// Streamable HTTP transport is `--transport http`.
export function buildClaudeCommand(url: string, accessKey: string, serverName: string): string {
  return `claude mcp add --transport http ${serverName} ${shellArg(url)} --header ${shellArg(`Authorization: ${buildBearerValue(accessKey)}`)}`;
}

// A generic MCP server config block for clients that use a JSON file
// (the MCP spec calls this transport streamable-http; "http" is the common alias).
export function buildMcpJson(url: string, accessKey: string, serverName: string): string {
  return JSON.stringify(
    {
      mcpServers: {
        [serverName]: {
          type: "http",
          url,
          headers: { Authorization: `Bearer ${accessKey}` },
        },
      },
    },
    null,
    2,
  );
}

// Gemini CLI, user scope: the default project scope would write the access key
// into the project's .gemini/settings.json.
export function buildGeminiCommand(url: string, accessKey: string, serverName: string): string {
  return `gemini mcp add --scope user --transport http --header ${shellArg(`Authorization: ${buildBearerValue(accessKey)}`)} ${serverName} ${shellArg(url)}`;
}

// Antigravity CLI reads ~/.gemini/config/mcp_config.json (serverUrl + headers).
// Its 180 s per-call default would cut off Phoenix's longest holds (a Zigbee
// network map or an ESPHome build wait, up to 230 s), so the entry raises it.
export function buildAntigravityJson(url: string, accessKey: string, serverName: string): string {
  return JSON.stringify({
    mcpServers: {
      [serverName]: { serverUrl: url, headers: { Authorization: buildBearerValue(accessKey) }, timeoutSeconds: 330 },
    },
  }, null, 2);
}

// The value for an Authorization header (for GUI clients that take a header
// key/value, like Codex's "Connect to a custom MCP" form).
export function buildBearerValue(accessKey: string): string {
  return `Bearer ${accessKey}`;
}

// Codex shares its HTTP MCP configuration across local clients.
export function buildCodexEnv(accessKey: string, envVar: string): string {
  return `export ${envVar}=${shellArg(accessKey)}`;
}
export function buildCodexCommand(url: string, serverName: string, envVar: string): string {
  return `codex mcp add ${serverName} --url ${shellArg(url)} --bearer-token-env-var ${envVar}`;
}
export function buildCodexConfig(url: string, serverName: string, envVar: string): string {
  // Codex ends a tool call at its tool timeout whatever progress arrives; 330 s outlasts
  // the longest hold Phoenix makes (a Zigbee network map or an ESPHome build wait, up to 230 s).
  return `[mcp_servers.${serverName}]\nurl = ${JSON.stringify(url)}\nbearer_token_env_var = ${JSON.stringify(envVar)}\ntool_timeout_sec = 330`;
}

export function buildHarnessConfig(url: string, accessKey: string, accessKeyName: string): string {
  const name = harnessServerName(accessKeyName);
  return `- insert:\n    - id: mcp-phx-${name}\n      name: '@deepseek-ai/dsh-mcp-client'\n      config:\n        serverName: ${JSON.stringify(name)}\n        transport: streamable-http\n        url: ${JSON.stringify(url)}\n        headers:\n          Authorization: ${JSON.stringify(buildBearerValue(accessKey))}\n        toolCallTimeoutMs: 330000`;
}

// Cursor reads remote servers from ~/.cursor/mcp.json using url + headers
// (no "type" field), so it gets its own builder.
export function buildCursorJson(url: string, accessKey: string, serverName: string): string {
  return JSON.stringify(
    { mcpServers: { [serverName]: { url, headers: { Authorization: `Bearer ${accessKey}` } } } },
    null,
    2,
  );
}

export interface AgentBlock {
  title?: string;
  hint?: string;
  code?: string;
  // Labeled key/value pairs to copy individually (e.g. a GUI header key + value).
  fields?: { label: string; value: string }[];
  // Numbered steps to follow in the client's own screens.
  steps?: string[];
}
export interface AgentTab {
  key: string;
  label: string;
  href: string;
  intro?: string;
  blocks: AgentBlock[];
}

// Per-agent connection instructions, default first (Claude Code). accessKeyName
// drives each client's per-access-key server name (and Codex env var), so entries can
// coexist without replacing one another. Harness is an external client, separate
// from Agent Chat providers.
export function buildAgentTabs(url: string, accessKey: string, accessKeyName: string): AgentTab[] {
  const serverName = mcpServerName(accessKeyName);
  const envVar = codexAccessKeyEnv(accessKeyName);
  return [
    {
      key: "claude",
      label: "Claude",
      href: "https://code.claude.com/docs/en/mcp",
      blocks: [
        { hint: t("wizard.agentClaudeHint"), code: buildClaudeCommand(url, accessKey, serverName) },
      ],
    },
    {
      key: "gemini",
      label: "Gemini CLI",
      href: "https://geminicli.com/docs/tools/mcp-server/",
      blocks: [{ hint: t("wizard.agentGeminiHint"), code: buildGeminiCommand(url, accessKey, serverName) }],
    },
    {
      key: "antigravity",
      label: "Antigravity CLI",
      href: "https://antigravity.google/docs/mcp?tab=cli",
      intro: t("wizard.agentAntigravityIntro"),
      blocks: [{ code: buildAntigravityJson(url, accessKey, serverName) }],
    },
    {
      key: "codex",
      label: "ChatGPT",
      href: "https://learn.chatgpt.com/docs/extend/mcp?surface=cli",
      intro: t("wizard.agentCodexIntro"),
      blocks: [
        {
          title: t("wizard.codexEnvTitle", { envVar }),
          hint: t("wizard.codexEnvHint", { envVar }),
          code: `${buildCodexEnv(accessKey, envVar)}\n${buildCodexCommand(url, serverName, envVar)}`,
        },
        {
          title: t("wizard.codexAppSettingsTitle"),
          hint: t("wizard.codexAppSettingsHint", { serverName }),
          fields: [
            { label: t("wizard.codexServerNameLabel"), value: serverName },
            { label: t("wizard.codexHeaderKeyLabel"), value: "Authorization" },
            { label: t("wizard.codexHeaderValueLabel"), value: buildBearerValue(accessKey) },
          ],
        },
        {
          title: t("wizard.codexConfigFileTitle"),
          hint: t("wizard.codexConfigFileHint"),
          code: buildCodexConfig(url, serverName, envVar),
        },
      ],
    },
    {
      key: "cursor",
      // Cursor became Grok Build; the key and its mcp.json format stay.
      label: "Grok Build (formerly Cursor)",
      href: "https://docs.grok.com/build/agents-window/mcp",
      intro: t("wizard.agentCursorIntro"),
      blocks: [{ code: buildCursorJson(url, accessKey, serverName) }],
    },
    {
      key: "deepseek-harness",
      label: t("wizard.agentHarnessLabel"),
      href: "https://www.deepseek.com/en/harness/",
      intro: t("wizard.agentHarnessIntro"),
      blocks: [
        {
          title: t("wizard.harnessConfigTitle"),
          hint: t("wizard.harnessConfigHint"),
          code: buildHarnessConfig(url, accessKey, accessKeyName),
        },
        {
          title: t("wizard.harnessLaunchTitle"),
          hint: t("wizard.harnessLaunchHint"),
          code: 'npx @deepseek-ai/dsh web --patch "$PWD/phoenix.cordis.yml"',
        },
      ],
    },
    {
      key: "other",
      label: t("wizard.agentOtherLabel"),
      href: "https://modelcontextprotocol.io/",
      intro: t("wizard.agentOtherIntro"),
      blocks: [{ code: buildMcpJson(url, accessKey, serverName) }],
    },
  ];
}

// Apps that sign in with OAuth: nothing secret is pasted. `url` is the instance's HTTPS
// address, the one apps must use. Only clients that identify themselves with a Client ID
// Metadata Document can sign in, since Phoenix has no dynamic registration; Cursor, Gemini CLI
// and DeepSeek Harness can't, so they appear only with the key.
export function buildOAuthTabs(url: string, accessKeyName?: string): AgentTab[] {
  const approve = t("wizard.oauthStepApprove");
  // The key's own server name, as in its key setup, so an app can hold several keys side by side.
  const server = accessKeyName ? mcpServerName(accessKeyName) : "phoenix";
  return [
    {
      // One tab for Claude: a connector added in Claude also reaches Claude Code on the same account.
      key: "claude",
      label: "Claude",
      href: "https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp",
      blocks: [
        { steps: [t("wizard.oauthClaudeStep1"), t("wizard.oauthClaudeStep2"), t("wizard.oauthClaudeStep3"),
          t("wizard.oauthClaudeStep4"), approve] },
        { hint: t("wizard.oauthClaudeNote") },
        { title: t("wizard.oauthClaudeCodeTitle"), hint: t("wizard.oauthClaudeCodeNote"),
          code: `claude mcp add --transport http ${server} ${shellArg(url)}` },
        { steps: [t("wizard.oauthClaudeCodeStep1"), t("wizard.oauthClaudeCodeStep2", { server }), approve] },
      ],
    },
    {
      // One tab for ChatGPT: the Codex app is part of the ChatGPT desktop app. The Codex CLI signs in with
      // OpenAI's published client document from 0.148 on; older versions need the key.
      key: "chatgpt",
      label: "ChatGPT",
      href: "https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt",
      blocks: [
        { steps: [t("wizard.oauthChatgptStep1"), t("wizard.oauthChatgptStep2"), t("wizard.oauthChatgptStep3"),
          t("wizard.oauthChatgptStep4"), approve] },
        { hint: t("wizard.oauthChatgptNote") },
        { title: t("wizard.oauthCodexAppTitle"), steps: [t("wizard.oauthCodexAppStep1"), t("wizard.oauthCodexAppStep2"), approve] },
        { hint: t("wizard.oauthCodexCliNote", { server }), code: `codex mcp add ${server} --url ${shellArg(url)}` },
      ],
    },
    {
      key: "vscode",
      label: "VS Code",
      href: "https://code.visualstudio.com/docs/agent-customization/mcp-servers",
      blocks: [
        { steps: [t("wizard.oauthVscodeStep1", { server }), t("wizard.oauthVscodeStep2"), approve] },
        { hint: t("wizard.oauthVscodeToolsNote") },
      ],
    },
    // No Antigravity tab: Google documents a sign-in, but the IDE's own guide has none and a live try
    // found nothing to sign in from, so it connects with the key until a sign-in is confirmed.
  ];
}

// Per-agent "install the Phoenix MCP skill" guidance. The server's MCP
// instructions already link every connection to the same guide, so installing it
// locally is optional. Native skills expose their metadata first and load the
// guide when activated. Grok Build installs it in ~/.agents/skills, the one folder its app and
// its terminal both read.
export function buildSkillInstall(skillUrl: string, agentKey: string): AgentBlock[] {
  const title = t("wizard.skillInstallTitle");
  switch (agentKey) {
    case "claude":
      return [{
        title,
        hint: t("wizard.skillClaudeHint"),
        code: `mkdir -p ~/.claude/skills/phoenix && curl -fsSL ${shellArg(skillUrl)} -o ~/.claude/skills/phoenix/SKILL.md`,
      }];
    case "cursor":
      return [{
        title,
        hint: t("wizard.skillCursorHint"),
        code: `mkdir -p ~/.agents/skills/phoenix && curl -fsSL ${shellArg(skillUrl)} -o ~/.agents/skills/phoenix/SKILL.md`,
      }];
    case "gemini":
      return [{
        title,
        hint: t("wizard.skillGeminiHint"),
        fields: [{ label: t("wizard.skillGuideUrlLabel"), value: skillUrl }],
        code: `mkdir -p ~/.gemini/skills/phoenix && curl -fsSL ${shellArg(skillUrl)} -o ~/.gemini/skills/phoenix/SKILL.md`,
      }];
    case "codex":
      return [{
        title,
        hint: t("wizard.skillCodexHint"),
        fields: [{ label: t("wizard.skillGuideUrlLabel"), value: skillUrl }],
        code: `mkdir -p ~/.agents/skills/phoenix && curl -fsSL ${shellArg(skillUrl)} -o ~/.agents/skills/phoenix/SKILL.md`,
      }];
    case "antigravity":
      return [{
        title,
        hint: t("wizard.skillAntigravityHint"),
        fields: [{ label: t("wizard.skillGuideUrlLabel"), value: skillUrl }],
        // The folder the Antigravity CLI, app and IDE all read.
        code: `mkdir -p ~/.gemini/config/skills/phoenix && curl -fsSL ${shellArg(skillUrl)} -o ~/.gemini/config/skills/phoenix/SKILL.md`,
      }];
    case "deepseek-harness":
      return [{
        title,
        hint: t("wizard.skillHarnessHint"),
        fields: [{ label: t("wizard.skillGuideUrlLabel"), value: skillUrl }],
        code: `mkdir -p ~/.dsh/skills/phoenix && curl -fsSL ${shellArg(skillUrl)} -o ~/.dsh/skills/phoenix/SKILL.md`,
      }];
    default:
      return [{
        title,
        hint: t("wizard.skillOtherHint"),
        fields: [{ label: t("wizard.skillGuideUrlLabel"), value: skillUrl }],
        code: `curl -fsSL ${shellArg(skillUrl)} -o phoenix.md`,
      }];
  }
}

export interface TestPrompts {
  // A benign read that reliably trips connection detection (any authenticated MCP call counts).
  read: string;
  // A control action on the entity the wizard granted.
  action: string | null;
}

export function buildTestPrompt(friendlyName: string): TestPrompts {
  // Translated on purpose: the prompt is what the agent reads, so its language
  // is also the instruction for which language to answer in. An English prompt
  // in a Chinese panel gets an English reply.
  return {
    read: t("wizard.promptRead"),
    action: t("wizard.promptAction", { name: friendlyName }),
  };
}

// The first entity granted full (GREEN = WRITE) access in a permission tree, or
// null. The wizard grants exactly one, so this identifies the chosen entity.
export function firstGreenEntity(tree: PermissionTree): string | null {
  for (const [entityId, node] of Object.entries(tree.entities)) {
    if (node.state === "GREEN") return entityId;
  }
  return null;
}

// Resolve the granted target to a concrete entity ID, accepting a grant made at
// the entity, device, or domain level (a device or domain grant cascades to its
// entities). Returns the first matching entity so the wizard always has a real
// entity to build its test prompt from, no matter which node the user clicked.
export function firstGreenTarget(tree: PermissionTree, entityTree: EntityTree | null): string | null {
  const direct = firstGreenEntity(tree);
  if (direct) return direct;
  if (!entityTree) return null;

  const greenDevices = new Set(
    Object.entries(tree.devices).filter(([, n]) => n.state === "GREEN").map(([d]) => d),
  );
  const greenDomains = new Set(
    Object.entries(tree.domains).filter(([, n]) => n.state === "GREEN").map(([d]) => d),
  );
  if (greenDevices.size === 0 && greenDomains.size === 0) return null;

  for (const [domain, dt] of Object.entries(entityTree)) {
    if (greenDomains.has(domain)) {
      const ids = Object.keys(dt.entity_details);
      if (ids.length) return ids[0];
    }
    for (const [eid, info] of Object.entries(dt.entity_details)) {
      if (!info.device_id) continue;
      // A grant on a main device covers its parts' entities too.
      const parent = dt.devices[info.device_id]?.parent_device_id;
      if (greenDevices.has(info.device_id) || (parent && greenDevices.has(parent))) return eid;
    }
  }
  return null;
}
