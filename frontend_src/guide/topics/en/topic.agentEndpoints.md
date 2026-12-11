---
{ "id": "topic.agentEndpoints", "title": "Agent Endpoints", "parent": "topic.adminApi", "order": 60, "keywords": ["MCP endpoint", "JSON-RPC", "agent API", "phx_", "Streamable HTTP"], "sectionKeywords": { "routes": ["405", "trailing slash", "kill switch"], "oauth": ["OAuth", "PKCE", "well-known", "token endpoint", "refresh token", "phxo_", "phxr_", "Client ID Metadata Document"], "bearer": ["Authorization", "Bearer", "401", "WWW-Authenticate", "unauthorized"], "origin": ["Origin", "browser", "403", "CORS"], "mcp": ["POST", "JSON-RPC", "batch", "-32700", "-32600", "-32601", "SSE", "text/event-stream", "protocol version", "2026-07-28", "2025-03-26"], "sessions": ["Mcp-Session-Id", "legacy", "session limit", "initialize"], "end-session": ["DELETE", "close session"], "context": ["context document", "format=json", "entities"], "skill": ["SKILL.md", "skill guide", "Markdown"], "skill-mcp": ["skills/list", "skills/get", "resources/read", "skill://", "io.modelcontextprotocol/skills", "Skills extension", "digest", "sha256"], "device": ["Home-Assistant-Device-Id", "io.home-assistant/device_id", "device ID", "_meta", "area"], "rate-limit": ["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "Retry-After", "429", "rate_limited", "burst"] }, "covers": ["custom_components/phoenix_mcp/mcp_transport.py", "custom_components/phoenix_mcp/skill_view.py", "custom_components/phoenix_mcp/skills.py", "custom_components/phoenix_mcp/rate_limiter.py", "custom_components/phoenix_mcp/oauth_views.py", "custom_components/phoenix_mcp/oauth_flow.py", "custom_components/phoenix_mcp/oauth_client_metadata.py", "custom_components/phoenix_mcp/access_key_auth.py", "custom_components/phoenix_mcp/device_hint.py"] }
---
Agents reach Phoenix through these routes with a Phoenix access key (`phx_...`) or an OAuth sign-in, never a Home Assistant token. The [skill guide](guide:#skill) needs neither.

Related: [Connecting External Apps](guide:topic.connecting), [Access keys](guide:topic.security#keys)

## Routes {#routes}

```
POST   /api/phoenix-mcp
DELETE /api/phoenix-mcp
GET    /api/phoenix-mcp/context
GET    /api/phoenix-mcp/skill
```

Agents send MCP requests to `POST /api/phoenix-mcp`, close legacy sessions with `DELETE`, read their key's context from `/context`, and fetch the skill guide from `/skill`. Apps that sign in with OAuth also use [the sign-in routes](guide:#oauth).

- POST and DELETE also work with a trailing slash, `/api/phoenix-mcp/`.
- `GET /api/phoenix-mcp` answers `405`.
- If you turn on the kill switch while Home Assistant is running, these routes answer `503`.
- If Home Assistant started with the kill switch on, these routes and [the sign-in routes](guide:#oauth) answer `404` until you turn it off.

## Sending the key {#bearer}

Send the key in the `Authorization` header as `Bearer phx_...`. The key is `phx_` followed by 64 characters. Never put it in the URL. Phoenix refuses a `token` or `access_token` query parameter, and any other parameter that holds a key or an OAuth token, even with a correct header.

An app that signed in with OAuth sends its access token the same way, as `Bearer phxo_...`. The token stands for the key that the sign-in was approved for. Every key check in this section applies to that key.

Every route but the skill checks the key, in this order:

| Status | `error` | When |
|---|---|---|
| 503 | `service_unavailable` | Phoenix is starting or shutting down. |
| 503 | `service_unavailable` | The kill switch is on. |
| 401 | `unauthorized` | The URL has a `token` or `access_token` query parameter, or another one that holds a key or an OAuth token. |
| 401 | `unauthorized` | The `Authorization` header doesn't start with `Bearer `. |
| 401 | `unauthorized` | The value isn't a complete key or OAuth access token. |
| 401 | `unauthorized` | No key has this value. |
| 401 | `unauthorized` | The key is revoked or has expired. An expired key moves to the archive. |
| 429 | `rate_limited` | The key is over its rate limit. See [Rate limits](guide:#rate-limit). |

Every `401` carries `WWW-Authenticate: Bearer realm="Phoenix MCP"`. If any key allows OAuth sign-in and the request arrives over HTTPS at one of Home Assistant's own URLs, the header also names `resource_metadata`. In that case, the header also includes `error="invalid_token"` for an ended OAuth token.

Phoenix updates the `last_used_at` of a key that passes these checks, even when the rate limit then refuses the request.

When a `phx_` key is unknown, revoked, or expired, Home Assistant's log gets a warning with the client's address, never the key. After the first one, each address gets at most one warning every 10 minutes, with a count of the refusals since.

Phoenix doesn't log a missing or malformed key. Apps send requests without a key on purpose to find the sign-in page.

When one of these checks fails, the body is simpler than the admin API's, with only `error` and `message`. These errors carry `X-Phoenix-Request-ID` but no `message_key` and no `Cache-Control`.

```json
{ "error": "unauthorized", "message": "Unauthorized." }
```

Related: [Errors](guide:topic.adminApi#errors)

## OAuth sign-in {#oauth}

Phoenix runs its own OAuth 2.1 server for apps that can't send a key. Phoenix never uses Home Assistant's own sign-in and refuses its tokens.

```
GET    /.well-known/oauth-protected-resource/api/phoenix-mcp
GET    /.well-known/oauth-authorization-server/api/phoenix-mcp/oauth
GET    /api/phoenix-mcp/oauth/authorize
POST   /api/phoenix-mcp/oauth/token
POST   /api/phoenix-mcp/oauth/revoke
```

- The issuer is your HTTPS address followed by `/api/phoenix-mcp/oauth`. Its document is also served at both OpenID discovery paths.
- Apps name themselves with a Client ID Metadata Document, where `client_id` is an HTTPS address. There's no dynamic registration.
- Phoenix accepts only S256 PKCE. If an app sends `resource`, it must be your address followed by `/api/phoenix-mcp`.
- Authorize sends the browser to the Phoenix panel, where an administrator approves the sign-in for one key. It answers the same way whether or not a sign-in period is open. Authorization responses carry `iss`.
- A code works once, within 60 seconds. A wrong client, redirect, resource, or PKCE verifier uses it up. Using a code again within 60 seconds of its first use ends the sign-in it produced.
- Access tokens (`phxo_`) last one hour, but a tool call already running when the hour ends still finishes and answers.
- Each refresh replaces the refresh token (`phxr_`), and earlier access tokens stop working within 60 seconds.
- Within 60 seconds, an app can use a replaced refresh token twice more, in case an answer got lost or it refreshed several times at once.
- A fourth use, any later use, or reuse of an older refresh token ends the sign-in.
- Revoke takes either token and ends the whole sign-in.

These routes answer `404` if no key allows OAuth sign-in, or if a request didn't arrive over HTTPS at one of Home Assistant's own URLs. The kill switch doesn't change that. Otherwise, if you turn on the kill switch while Home Assistant is running, they answer `503`.

Each address can make 30 requests a minute to them. IPv6 addresses count by their /64 block.

Related: [Apps that sign in with OAuth](guide:topic.connecting#oauth), [OAuth sign-in endpoints](guide:topic.adminApiKeys#oauth)

## Browser origins {#origin}

The MCP endpoint and the context route refuse requests from web pages on other sites. If a request's `Origin` header isn't one of Home Assistant's own URLs, Phoenix answers `403` with `forbidden` and the message "Origin not allowed." It checks this before the key.

Desktop and command-line apps don't send `Origin`, so this check doesn't affect them.

## The MCP endpoint {#mcp}

`POST /api/phoenix-mcp` takes one JSON-RPC message or a batch. The body can be up to 1 MiB. Phoenix supports protocol revisions `2026-07-28` and `2025-03-26` (legacy).

| Status | Body | When |
|---|---|---|
| 200 | JSON-RPC result | A request succeeded. |
| 202 | None | The message was a notification. |
| 400 | JSON-RPC error `-32700` | The body is empty or isn't valid JSON. |
| 400 | JSON-RPC error `-32600` | The body isn't a JSON object or batch. |
| 200 | JSON-RPC error `-32601` | Legacy: the method doesn't exist. |
| 404 | JSON-RPC error `-32601` | `2026-07-28`: the method doesn't exist. |
| 400 | JSON-RPC error `-32600` | A batch under `2026-07-28`, or a legacy batch that's empty, too big, or contains `initialize`. |
| 400 | JSON-RPC errors, or none | A legacy batch with no request in it, where Phoenix refused a message. |
| 400 | None | A request has no `id`. |
| 400 | JSON-RPC error `-32020` or `-32600` | The request repeats a protocol header or the session header. `2026-07-28` answers `-32020`, and legacy answers `-32600`. |
| 413 | `request_too_large` | The body is over 1 MiB. |
| 400 | `invalid_request` | The body can't be read, or hasn't finished arriving after 30 seconds. |
| 403 | `forbidden` | The `Origin` isn't allowed. |
| 503 | `service_unavailable` | Phoenix is starting or shutting down, or the kill switch is on. |

A protocol header that doesn't match the request answers JSON-RPC error `-32020`. An unsupported protocol version answers `-32022`.

To get the response as a stream, send `Accept: text/event-stream`. Phoenix sends the single response as one SSE `message` event, with a keepalive every 15 seconds while it works.

### Batches {#batches}

Only legacy requests can be batches. When a batch has more than 50 items, more than the key's burst, or more than its per-minute limit, Phoenix refuses it with `400` and `-32600`.

Phoenix charges the whole batch against the rate limit before running it. When too little of the limit is left, the batch answers `429` with `rate_limited` and `Retry-After`, and nothing in it runs.

If the key stops being valid or its permissions change while a batch runs, Phoenix withholds the results and answers the requests with `-32000`. A write that Phoenix already sent might instead get a normal result that says the action was sent and its result withheld. Check Home Assistant before you repeat an action.

### Legacy sessions {#sessions}

Under the legacy revision, `initialize` returns an `Mcp-Session-Id` header. Send it on every later request.

- Phoenix holds at most 256 sessions in all and 8 per key.
- A session closes after one hour without use, or after 60 seconds if it never finishes initializing.
- When the session limit is reached, Phoenix closes the key's least recently used idle session.
- When none is idle, the request answers `429` with JSON-RPC error `-32000` and `Retry-After`.
- An unknown `Mcp-Session-Id` answers `404` with `-32000`. A missing one answers `400`.

When the key's own sessions are all busy, `Retry-After` is 5 seconds. Otherwise it's the time until the stalest session expires, at least 5 seconds.

### Ending a session {#end-session}

`DELETE /api/phoenix-mcp` closes a legacy session. It runs the same readiness, origin, and key checks as POST, but applies only the per-minute rate limit. The response is `204` with no body.

| Status | `error` | When |
|---|---|---|
| 400 | `invalid_request` | The `Mcp-Session-Id` header is missing or repeated. |
| 404 | `not_found` | The session doesn't exist, has expired, or belongs to another key. |
| 405 | None | The request names protocol revision `2026-07-28`, which has no sessions. |

### The requesting device {#device}

An app can name the Home Assistant device it speaks for, as it does with Home Assistant's own MCP server. Send the device ID in the `Home-Assistant-Device-Id` header, or in the request's `_meta` under `io.home-assistant/device_id`. If both are sent, the `_meta` value wins. A `null` in `_meta` means no device.

If the key can read the device, Phoenix uses its area in two ways:

- If a built-in command such as `intent__HassTurnOn` uses a name that two entities share, it acts on the one in that area. If the command waits for your approval, it still uses that area when you approve it.
- Some commands name no area, such as "turn on the lights". For those, the replies to `initialize`, `server/discover`, and `prompts/get` tell the agent to use the device's area.

If the device is unknown, the key can't read it, or the ID is malformed, Phoenix acts as if no device was sent.

## Context {#context}

`GET /api/phoenix-mcp/context` describes what the key can reach, in plain text by default or as JSON with `?format=json`. It checks the key and applies the rate limit as the MCP endpoint does. Phoenix records each allowed call in the audit log, unless your log settings leave it out.

| Field | Type | Notes |
|---|---|---|
| `access_key_name` | string | |
| `pass_through` | boolean | |
| `persona` | string | |
| `notes` | string or null | The key's notes. |
| `entities` | array | Each has `entity_id`, `permission` (`READ` or `READ/WRITE`), `area_id` and, when set, `hint`. |
| `capability_flags` | object | The capability values that apply to the agent. |
| `rate_limit` | object | `requests_per_minute` and `burst_per_second`. |

A {{label:personas.home_companion.label}} key gets only `access_key_name`, `persona`, an empty `entities`, `capability_flags`, and `message`.

## Skill {#skill}

`GET /api/phoenix-mcp/skill` answers with the whole Phoenix MCP skill guide as Markdown (`text/markdown`). The route needs no key and has no rate limit. The guide contains nothing about your home and is the same for everyone.

While Phoenix is starting or shutting down, or the kill switch is on, this route answers `503` with the plain text "Service unavailable." Its responses carry no `X-Phoenix-Request-ID`.

### Skill over MCP {#skill-mcp}

The MCP endpoint serves the guide as a skill named `phoenix`, through the Skills extension. `server/discover` and `initialize` both declare `io.modelcontextprotocol/skills` in their capabilities. An app that supports MCP skills finds the guide there, so you don't need to install it.

```
skills/list      the phoenix skill
skills/get       uri: skill://phoenix/SKILL.md
resources/read   uri: skill://phoenix/SKILL.md
```

- Phoenix checks the key or OAuth token for these methods, as for any other MCP request. It records each call in the audit log, unless your log settings leave it out.
- Phoenix trims each key's guide to the tools that `tools/list` offers that key. For example, a read-only key gets no advice on writing automations or dashboards. When the key's tools change, its guide changes too.
- A {{label:personas.home_companion.label}} key is the exception and gets no guide. `skills/list` answers it with an empty list, and `skills/get` and `resources/read` with `-32602`.
- Each `skills/list` entry gives the skill's name and description, and the `sha256:` digest and size in bytes of `SKILL.md`. The digest and size match the bytes that `resources/read` returns to the same key.
- All three methods mark their results with `cacheScope` set to `private`. That tells a shared cache not to give one key's guide to another key.
- `skills/get` with any other `uri` answers `-32602`.

Related: [What the agent is told](guide:topic.connecting#primer)

## Rate limits {#rate-limit}

Each key has two limits: `rate_limit_requests` counts requests over a sliding 60 seconds, and `rate_limit_burst` counts requests in any one second. Set `rate_limit_burst` to 0 to disable the burst limit. Set `rate_limit_requests` to 0 to disable both.

A lone `notifications/initialized` and a session `DELETE` count toward the minute but never the burst.

Related: [{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

### Limit headers {#limit-headers}

Successful MCP responses tell the agent where it stands:

```http
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 47
X-RateLimit-Reset: 1793612345
```

| Header | Meaning |
|---|---|
| `X-RateLimit-Limit` | The key's `rate_limit_requests`. |
| `X-RateLimit-Remaining` | Requests left in the current 60 seconds, after this one. A batch counts every item. |
| `X-RateLimit-Reset` | Unix time, in whole seconds, when the oldest request in the window drops out of it. |

These headers appear only on `200` JSON and SSE responses from `POST /api/phoenix-mcp`, and on its batch responses. Notifications, protocol errors, other errors, DELETE, context, and skill don't get them. A key with rate limiting off gets none.

### When the limit is hit {#limit-hit}

The request answers `429` with `rate_limited` and a `Retry-After` header in seconds, at least 1. It's the time until enough old requests drop out of the minute or burst window. A `429` carries no `X-RateLimit` headers.

```json
{ "error": "rate_limited", "message": "Rate limit exceeded." }
```

Wait for `Retry-After` before you try again.

Related: [Key statistics](guide:topic.adminApiKeys#key-stats)
