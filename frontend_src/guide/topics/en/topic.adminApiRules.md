---
{"id": "topic.adminApiRules", "title": "Rule Endpoints", "parent": "topic.adminApi", "order": 32, "keywords": ["rules API", "global rules", "allow", "confirm", "read_only", "hide"], "sectionKeywords": {"shared": ["rulesUnreadable", "rulesSaveFailed", "503", "audit log"], "list-rules": ["rules", "unreadable", "integration_names", "area_names"], "set-rule": ["level", "mode", "ruleLevelInvalid", "ruleModeInvalid", "entities", "devices", "areas", "integrations", "domains"], "clear-rules": ["remove all", "starter rules"], "effective-rule": ["rules-effective", "entity_id", "device_id", "inherited", "which rule applies", "deviceNotFound"]}, "covers": ["custom_components/phoenix_mcp/admin/rules.py", "custom_components/phoenix_mcp/rules.py"]}
---
These endpoints read and change [guardrails](guide:workspace.guardrails), which the API calls rules. They apply to every access key. Signing in, the error body, and request bodies work as described in [Admin API](guide:topic.adminApi).

Related: [Errors](guide:topic.adminApi#errors), [Request bodies](guide:topic.adminApi#bodies)

## For every rule endpoint {#shared}

A rule is one of `allow`, `confirm`, `read_only`, or `hide`. Set each rule on one of five levels: `entities`, `devices`, `areas`, `integrations`, or `domains`. An entity follows the rule from the most specific level that has one. If no level has a rule, the entity is `allow`.

If Home Assistant turned a switch into another type, the switch also follows the new entity's rule when that rule is stricter. A switch with its own rule follows only that rule.

If you rename an entity, its rule stays with it.

The endpoints that change rules can return these errors:

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 503 | `service_unavailable` | `adminError.rulesUnreadable` | Phoenix can't read the guardrails file. The message says how to repair it. |
| 503 | `service_unavailable` | `adminError.rulesSaveFailed` | Phoenix couldn't save the change, so the previous rules still apply. |

Every change adds an audit log entry with the request path, unless your log settings leave it out.

## List the rules {#list-rules}

```
GET    /api/phoenix-mcp/admin/rules
```

The response is `{ rules, unreadable, integration_names, area_names }`. `rules` holds one object per level, each mapping an ID to its rule. Entities are listed by entity ID.

`integration_names` maps an integration's domain, such as `hue`, to its name, such as `Philips Hue`. It lists each integration that provides an entity or has a rule. `area_names` maps each area ID to the area's name.

If Home Assistant no longer lists an entity, its rule appears under the stored key, which you can use to change or remove it.

`unreadable` is `null`, or a message if Phoenix can't read the guardrails file. Until you repair the file, Phoenix hides every entity from agents, as if its mode were `hide`, and refuses any change to a rule.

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

`DELETE` removes every rule, including the two starter rules that set locks and alarm panels to `confirm`. The response is `{ rules, unreadable }`, and every level in `rules` is an empty object. If Phoenix can't read the guardrails file, it refuses the request with `adminError.rulesUnreadable`. Use `wipe_rules` in [Wiping data](guide:topic.adminApiSettings#wipe) instead.

## Find the rule for an entity {#effective-rule}

```
GET    /api/phoenix-mcp/admin/rules-effective?entity_id={entity_id}
GET    /api/phoenix-mcp/admin/rules-effective?device_id={device_id}
```

An entity's response is `{ entity_id, mode, level, key, inherited }`, and a device's is `{ device_id, mode, level, key, inherited }`. A device takes the first rule set on the device itself, its main device, its area, or its integration, in that order.

`level` and `key` name where the rule is set, and both are `null` when no level has a rule. If the guardrails file is unreadable, `mode` is `hide` and `level` is `unreadable`.

`inherited` has the same `mode`, `level`, and `key` fields. It shows the rule that would apply if the entity or device had no rule of its own.

| Status | `error` | `message_key` | When |
|---|---|---|---|
| 400 | `invalid_request` | `adminError.badEntityId` | `entity_id` is missing or malformed. |
| 400 | `invalid_request` | `adminError.nodeIdTooLong` | `device_id` is too long. |
| 400 | `invalid_request` | `adminError.nodeIdInvalidChars` | `device_id` contains characters an ID can't have. |
| 404 | `not_found` | `adminError.deviceNotFound` | No device has that ID. |
