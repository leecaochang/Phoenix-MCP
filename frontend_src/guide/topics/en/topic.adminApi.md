---
{ "id": "topic.adminApi", "title": "Admin API", "parent": "topic.about", "order": 60, "keywords": ["API", "REST", "developer", "endpoint", "integration", "script", "curl"], "sectionKeywords": { "auth": ["authentication", "long-lived access token", "401", "403", "administrator", "Bearer"], "responses": ["envelope", "X-Phoenix-Request-ID", "Cache-Control", "204"], "errors": ["error code", "message_key", "message_params", "message_passthrough", "status code"], "bodies": ["413", "request body", "JSON", "pagination", "limit", "offset"], "ids": ["node id", "entity id", "domain"], "states": ["GREY", "YELLOW", "GREEN", "RED", "permission state"] }, "covers": ["custom_components/phoenix_mcp/admin/common.py", "custom_components/phoenix_mcp/admin/registry.py", "custom_components/phoenix_mcp/agent_chat_views.py", "custom_components/phoenix_mcp/provider_constants.py", "custom_components/phoenix_mcp/const.py"] }
---
The panel manages Phoenix through the admin API. Use it from a script, an automation tool, or your own app.

Related: [Access Key Endpoints](guide:topic.adminApiKeys), [Approval and Change Endpoints](guide:topic.adminApiApprovals), [Rule Endpoints](guide:topic.adminApiRules), [Agent Chat Endpoints](guide:topic.adminApiChat), [Settings and System Endpoints](guide:topic.adminApiSettings), [Health Checkup Endpoints](guide:topic.adminApiHealth), [Agent Endpoints](guide:topic.agentEndpoints)

## Signing in {#auth}

Every admin endpoint needs a Home Assistant administrator. All of them are under `/api/phoenix-mcp/admin`, except `/api/phoenix-mcp/agentcli/chat`, which runs an [{{label:agentchat.title}} turn](guide:topic.adminApiChat#chat). Send any administrator's token, such as a long-lived access token, as `Authorization: Bearer <token>`.

- Without a valid token, Home Assistant itself answers `401` before Phoenix runs, with no JSON body.
- A signed-in user who isn't an administrator gets `403` with error `forbidden`.
- While Phoenix is starting or reloading, every endpoint answers `503` with error `service_unavailable`, except the translation catalog at `/api/phoenix-mcp/admin/catalog/{language}`.
- Phoenix access keys (`phx_...`) and OAuth sign-in tokens can't call these endpoints. Those credentials are for agents only.

While the kill switch is on, the admin API keeps working. Phoenix refuses only these calls:

- {{label:agentchat.title}} turns
- Enabling OAuth sign-in for a key, opening a sign-in period, and reading or approving an app's sign-in request
- [{{label:settings.healthLabel}} calls](guide:topic.adminApiHealth) that start or extend Health access, start a scan, check or fix findings, queue a restart, translate the review, or read update notes
- Approving a waiting request, except a configuration recovery review

When Phoenix refuses an approval this way, it also cancels the request.

Related: [The administrator side](guide:topic.security#admin)

## Responses {#responses}

A successful call answers `200` or `201` with a JSON body, or `204` with no body.

Every admin API response that Phoenix sends carries `X-Phoenix-Request-ID`. Phoenix writes it to Home Assistant's log at the info level, and to the audit entry of a change. Responses with a body add `Cache-Control: no-store`, except the {{label:agentchat.title}} stream, which sends `no-cache`.

While logging is enabled and {{label:settings.logAllowedLabel}} is on, Phoenix records API changes in the audit log under the administrator who made them. Phoenix doesn't record reads, but it records approval decisions even while {{label:settings.logAllowedLabel}} is off.

## Errors {#errors}

When a call fails, Phoenix returns a status code and this body:

```json
{
  "error": "invalid_request",
  "message": "English description of the problem.",
  "message_key": "adminError.badJson",
  "message_params": {}
}
```

- In your code, check the `error` code instead of `message`.
- `message_key` names the panel's translation of the message, and `message_params` fills it in. `message_params` appears only when the message has values.
- Text from outside Phoenix, such as an AI provider's own error, comes with `message_passthrough: true` instead of a key.

| Code | Usual status | Meaning |
|---|---|---|
| `invalid_request` | 400 | The request is malformed or a value is out of range. |
| `unauthorized` | 401 | Not signed in. Home Assistant normally answers first, as [Signing in](guide:#auth) describes. If Phoenix answers, `message_key` is `adminError.authRequired`. |
| `forbidden` | 403 | You're not an administrator, presets are disabled, or the access key no longer has the capability. |
| `not_found` | 404 | The item doesn't exist. |
| `conflict` | 409 | The current state doesn't allow this, such as a name already taken or a disabled {{label:settings.healthLabel}}. |
| `already_exists` | 409 | The item already exists. |
| `stale_version` | 409 | Another change landed first. Read again and retry. |
| `restore_unverified` | 409 | A restore was sent, but the result doesn't match. Check before retrying. |
| `oauth_busy` | 404 | Too many sign-in requests from the same IP address are already waiting. See [OAuth sign-in](guide:topic.adminApiKeys#oauth). |
| `request_too_large` | 413 | The body is over its size limit. |
| `internal_error` | 500 | Something failed inside Phoenix. |
| `service_unavailable` | 503 | Phoenix is starting, the kill switch is on, or something the call needs isn't available, such as a file Phoenix can't save. |

## Request bodies {#bodies}

Send a JSON object of up to 1 MiB. An {{label:agentchat.title}} turn can be larger, because [its images](guide:topic.adminApiChat#chat-images) have their own limits. An empty body counts as `{}`. Phoenix reads the body as JSON whatever the Content-Type says.

| Problem | Status | `message_key` |
|---|---|---|
| Body over its size limit | 413 | `adminError.bodyTooLarge` |
| Body can't be read, or hasn't finished arriving after 2 minutes | 400 | `adminError.bodyUnreadable` |
| Not valid JSON | 400 | `adminError.badJson` |
| JSON that isn't an object | 400 | `adminError.bodyNotObject` |

Most paged lists take `limit` and `offset`, both whole numbers of 0 or more. If a `limit` is over the endpoint's cap, Phoenix uses the cap. If a value is negative, Phoenix answers `400` with `adminError.paginationNonNegative`, and if it isn't a whole number, with `adminError.badPagination`.

## IDs in paths {#ids}

- A domain is lowercase letters, digits, and underscores, starting with a letter, such as `light`.
- An entity ID is a domain, a dot, and lowercase letters, digits, and underscores, such as `light.kitchen`.
- A device ID is Home Assistant's device registry ID.
- These IDs are at most 255 characters and can't contain `<`, `>`, `"`, `'`, `&`, or `;`.

## Permission states {#states}

The API names the four permission states differently from the panel:

| API | Panel | Meaning |
|---|---|---|
| `GREY` | N | No setting of its own. Follows the level above. |
| `YELLOW` | R | Read only. |
| `GREEN` | W | Read and control. |
| `RED` | D | Deny. |

Related: [How a Permission Is Decided](guide:topic.permissionResolution)
