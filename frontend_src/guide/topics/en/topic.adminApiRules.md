---
{"id": "topic.adminApiRules", "title": "Rule Endpoints", "parent": "topic.adminApi", "order": 32, "keywords": ["rules API", "global rules", "allow", "confirm", "read_only", "hide"], "sectionKeywords": {"shared": ["rulesUnreadable", "rulesSaveFailed", "503", "audit log"], "list-rules": ["rules", "unreadable"], "set-rule": ["level", "mode", "ruleLevelInvalid", "ruleModeInvalid", "entities", "devices", "areas", "integrations", "domains"], "clear-rules": ["remove all", "starter rules"], "effective-rule": ["rules-effective", "entity_id", "which rule applies"]}, "covers": ["custom_components/phoenix_mcp/admin/rules.py", "custom_components/phoenix_mcp/rules.py"]}
---
These endpoints read and change the rules that apply to every access key. Signing in, the error body, and request bodies work as described in [Admin API](guide:topic.adminApi).

Related: [Errors](guide:topic.adminApi#errors), [Request bodies](guide:topic.adminApi#bodies)

## For every rule endpoint {#shared}

A rule is one of `allow`, `confirm`, `read_only`, or `hide`. Set each rule on one of five levels: `entities`, `devices`, `areas`, `integrations`, or `domains`. An entity follows the rule from the most specific level that has one. If no level has a rule, the entity is `allow`.

If you rename an entity, its rule stays with it.

The endpoints that change rules can return these errors:

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.rulesUnreadable` | Phoenix can't read the rules file. The message says how to repair it. |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix couldn't save the change, so the previous rules still apply. |

Every change adds an audit log entry with the request path.

## List the rules {#list-rules}

```
GET    /api/phoenix-mcp/admin/rules
```

The response is `{ rules, unreadable }`. `rules` holds one object per level, each mapping an ID to its rule. Entities are listed by entity ID.

`unreadable` is `null`, or a message when Phoenix can't read the rules file. Until you repair the file, every entity is `read_only` for agents and no rule can change.

## Set or remove a rule {#set-rule}

```
PUT    /api/phoenix-mcp/admin/rules/{level}/{id}
DELETE /api/phoenix-mcp/admin/rules/{level}/{id}
```

`PUT` sets the rule of one ID on one level. Send `{"mode": "confirm"}` with the rule you want. `DELETE` removes the rule. The ID then follows a broader level's rule, or `allow` if no level has one.

Use the ID that fits the level: an entity, device, or area ID, an integration's domain such as `hue`, or an entity domain such as `light`. The response is `{ level, key, mode }`. After a removal, `mode` is `null`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.ruleLevelInvalid` | `level` isn't one of the five levels. |
| 400 | `invalid_request` | `adminError.ruleModeInvalid` | `mode` is missing or isn't one of the four rules. |
| 400 | `invalid_request` | `adminError.badEntityId` | The entity ID is malformed. |
| 400 | `invalid_request` | `adminError.badDomain` | The domain is malformed. |
| 400 | `invalid_request` | `adminError.integrationNameInvalid` | The integration domain is malformed. |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | The ID is too long. |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | The ID contains characters an ID can't have. |

## Remove every rule {#clear-rules}

```
DELETE /api/phoenix-mcp/admin/rules
```

`DELETE` removes every rule, including the two starter rules that set locks and alarm panels to `confirm`. The response looks like the `GET` response, with no rules.

## Find the rule for an entity {#effective-rule}

```
GET    /api/phoenix-mcp/admin/rules-effective?entity_id={entity_id}
```

The response is `{ entity_id, mode, level, key }`. `level` and `key` name where the rule is set. Both are `null` when no level has a rule. If the rules file is unreadable, `mode` is `read_only` and `level` is `unreadable`.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badEntityId` | `entity_id` is missing or malformed. |
