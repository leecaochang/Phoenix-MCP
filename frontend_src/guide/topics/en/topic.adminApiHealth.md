---
{ "id": "topic.adminApiHealth", "title": "Health Checkup Endpoints", "parent": "topic.adminApi", "order": 60, "keywords": ["health", "checkup", "scan", "findings", "grant", "ignore", "exclusions"], "sectionKeywords": { "grant": ["consent", "extend", "end", "expires_at", "healthNoGrant", "healthAdminOnly"], "scan": ["progress", "cancel", "instance_id", "model", "summary"], "report": ["findings", "coverage", "new", "resolved", "ignored", "fixable"], "finding": ["check", "series", "fixed", "remains", "projection"], "ignores": ["until_changed", "seven_days", "always"], "verdicts": ["expected", "real", "verdict_by", "rule_severity", "triage", "healthVerdictInvalid"], "settings": ["battery_high_days", "sections"], "exclusions": ["areas", "labels", "integrations", "devices", "entities"], "places": ["usual sign-in places", "forget", "healthPlacesInvalid"] }, "covers": ["custom_components/phoenix_mcp/admin/health.py", "custom_components/phoenix_mcp/health/__init__.py", "custom_components/phoenix_mcp/health/agent.py", "custom_components/phoenix_mcp/health/battery.py", "custom_components/phoenix_mcp/health/context.py", "custom_components/phoenix_mcp/health/control.py", "custom_components/phoenix_mcp/health/findings.py", "custom_components/phoenix_mcp/health/fixes.py", "custom_components/phoenix_mcp/health/manager.py", "custom_components/phoenix_mcp/health/mesh.py", "custom_components/phoenix_mcp/health/plausible.py", "custom_components/phoenix_mcp/health/report.py", "custom_components/phoenix_mcp/health/scan.py", "custom_components/phoenix_mcp/health/scope.py", "custom_components/phoenix_mcp/health/sections.py", "custom_components/phoenix_mcp/health/silence.py", "custom_components/phoenix_mcp/health/store.py", "custom_components/phoenix_mcp/health/summary.py", "custom_components/phoenix_mcp/health/tidy.py", "custom_components/phoenix_mcp/health/triage.py", "custom_components/phoenix_mcp/health/update_review.py", "custom_components/phoenix_mcp/health/unused.py", "custom_components/phoenix_mcp/health/security.py", "custom_components/phoenix_mcp/health/security_files.py", "custom_components/phoenix_mcp/health/security_fix.py", "custom_components/phoenix_mcp/health/webhook_fix.py", "custom_components/phoenix_mcp/health/outside.py", "custom_components/phoenix_mcp/health/geo.py"] }
---
These endpoints run the Health checkup: a read-only scan of the whole home that ranks what is wrong and lets an agent fix it, one approval at a time. Signing in, the error body, and request bodies work as described in [Admin API](guide:topic.adminApi).

Every endpoint needs a Home Assistant administrator. While Health Checkup is turned off in Settings, all of them except the report answer `conflict` with `adminError.healthDisabled`. A missing Health checkup answers `service_unavailable` with `adminError.healthUnavailable`.

## Health access {#grant}

```
GET   /api/phoenix-mcp/admin/health/grant
POST  /api/phoenix-mcp/admin/health/grant
PATCH /api/phoenix-mcp/admin/health/grant
```

Health access lets the Health agent read the whole home for one hour. It can change something only to fix a finding of the current scan, and every change waits for your approval.

`POST` starts your access after you agree; a second `POST` replaces it. `PATCH` with `{"action": "extend"}` adds an hour, up to eight hours from when you agreed, and `{"action": "end"}` ends it now. Requests still waiting for approval are cancelled when access ends.

Each answers `active`, `id`, `expires_at`, and `scan` (the running scan's progress, or `null`). Starting access as someone who is not an administrator answers `forbidden` with `adminError.healthAdminOnly`. Extending without access answers `conflict` with `adminError.healthNoGrant`, and an unknown `action` answers `invalid_request` with `adminError.healthActionInvalid`.

Access is yours alone: other administrators start their own, and it ends when you stop being an administrator. It survives a Home Assistant restart until its time is up.

## Scans {#scan}

```
GET    /api/phoenix-mcp/admin/health/scan
POST   /api/phoenix-mcp/admin/health/scan
DELETE /api/phoenix-mcp/admin/health/scan
```

`POST` starts a scan as your Health access; one scan runs at a time for the whole home, and a second `POST` answers the running one.

Send `instance_id` and `model` to have that AI model review the findings and write a short summary when the scan ends. Without them, a decision model account reviews the findings when one is set.

`GET` answers `running` and `progress`, which lists each section as `waiting`, `running`, `done`, `off`, `timed_out`, `failed`, or `cancelled`. `DELETE` cancels it; sections that finished keep their results.

## Report {#report}

```
GET    /api/phoenix-mcp/admin/health/report
DELETE /api/phoenix-mcp/admin/health/report
```

Answers the last scan, shared by every administrator. `scan` holds when it ran and `coverage` per section. `summary` holds the model's text and, in `sent`, exactly what the model was given.

`DELETE` clears every scan result for all administrators: findings, summary, review and verdicts. Ignored findings, exclusions and settings stay, and fixes waiting for approval are cancelled. While a scan runs it answers `conflict` with `adminError.healthScanRunning`.

Each finding has a `ref`, `section`, `severity` (`high`, `medium`, `low`), `problem`, `name`, `params`, and either a `fix` or a `manual` reason. `ignored`, `new`, and `fixable` are worked out for you; `resolved` lists findings the last scan no longer found. A home never scanned answers `"scan": null`.

`scan.triage` says who reviewed the findings: `by` is `model`, `decision`, or `null` for no one. It also holds `model`, `judged`, `unjudged`, and `causes`, each a `cause` and the `refs` it covers. `sent` holds what the model received.

A row with `count` stands for that many findings of one kind, with a few `examples`; `calls` appears when the review took more than one call.

A reviewed finding has `verdict` (`expected`, `real`, `unsure`), `verdict_by` (`admin`, `model`, `decision`), and `triage`, the model's own answer. Its `severity` is the reviewed one; `rule_severity` appears when the rules ranked it differently.

Findings in the `control` section come from the model alone: `scan.control_review` holds its `model`, how many devices it `judged`, and in `sent` what it received. When no model could review them, `coverage.control` is `skipped` with `reason` `no_model` or `model_answer`.

When the home has no Zigbee network and no Thread network for Home Assistant to judge, `coverage.radio` is `skipped` with `reason` `no_radio`. Reports from earlier scans say `no_zigbee` instead.

## One finding {#finding}

```
POST /api/phoenix-mcp/admin/health/findings/{ref}/check
POST /api/phoenix-mcp/admin/health/findings/{ref}/fix
POST /api/phoenix-mcp/admin/health/fixes
GET  /api/phoenix-mcp/admin/health/findings/{ref}/series
```

`check` scans that finding's section again and answers `status`: `fixed` or `remains`. It needs your Health access. `series` answers a battery finding's daily levels, its `projection` to the empty level, and `replacements`. An unknown `ref` answers `not_found` with `adminError.healthFindingNotFound`.

`fix` queues, as your Health access, a fix that has nothing to choose. Examples are mapping the Zigbee mesh, turning on Zigbee2MQTT's offline reporting, removing a left-over entity, and making the only stored Thread network preferred. With several stored Thread networks, the agent makes the choice.

`fix` answers `outcome`, which is `pending_approval` while the scan waits for approval, and the queued request's `approval_id`. A finding whose fix needs choices answers `conflict` with `adminError.healthFixNeedsAgent`.

`fixes` takes `refs`: findings of one kind that share a fix, such as left-over entities or devices with one suggested area. It queues that fix in as few approvals as the batch limit allows, and answers `queued`, each with its `outcome`, `approval_id` and `count`.

Refs that are not a list answer `invalid_request` with `adminError.healthRefsInvalid`; findings with no shared fix answer `conflict` with `adminError.healthFixNeedsAgent`.

## Ignores {#ignores}

```
PUT    /api/phoenix-mcp/admin/health/ignores/{ref}
DELETE /api/phoenix-mcp/admin/health/ignores/{ref}
```

`PUT` with `mode` set to `until_changed`, `seven_days`, or `always` hides a finding for every administrator; `DELETE` brings it back. Any other mode answers `invalid_request` with `adminError.healthIgnoreModeInvalid`.

## Verdicts {#verdicts}

```
PUT    /api/phoenix-mcp/admin/health/verdicts/{ref}
DELETE /api/phoenix-mcp/admin/health/verdicts/{ref}
```

`PUT` with `verdict` set to `expected` or `real` overrules the review for every administrator; `real` also puts back the rules' severity. `DELETE` gives the finding back to the review. Any other verdict answers `invalid_request` with `adminError.healthVerdictInvalid`; an unknown finding, or one about a device MESA prohibits, answers `not_found`.

## Settings {#settings}

```
GET /api/phoenix-mcp/admin/health/settings
PUT /api/phoenix-mcp/admin/health/settings
```

The thresholds the scan ranks by, a switch for each section in `sections`, and the account and model the Health agent and the scan summary use. A `PUT` changes only the fields it sends.

| Setting | Default | Range |
|---|---|---|
| `battery_high_days` | 14 | 1 to 365 |
| `battery_medium_days` | 60 | 1 to 730 |
| `battery_empty_level` | 10 | 0 to 50 |
| `offline_grace_minutes` | 60 | 5 to 10080 |
| `automation_idle_days` | 90 | 0 to 3650, 0 turns it off |
| `database_window_days` | 1 | 1 or 7 |
| `instance_id` | empty | An AI account ID; empty means the one Agent Chat uses |
| `model` | empty | A model of that account; empty means the account's default |

## Exclusions {#exclusions}

```
GET /api/phoenix-mcp/admin/health/exclusions
PUT /api/phoenix-mcp/admin/health/exclusions
```

Lists of `areas`, `labels`, `integrations`, `devices`, and `entities` the scan skips. A rule follows current membership: a device you add to an excluded area is skipped too.

## Usual sign-in places {#places}

```
GET /api/phoenix-mcp/admin/health/places
POST /api/phoenix-mcp/admin/health/places
```

`GET` lists each user's remembered public sign-in addresses in `users`, with `user_id`, `name` and `places`. Each place has its `address` and when it was last `seen`. `learned` says whether the first checkup has learned them.

`POST` forgets. `user_id` and `address` forget one address, `user_id` alone forgets that user's, and an empty body forgets all and restarts learning. It answers the list, with the number of addresses removed in `forgotten`.

An `address` without a `user_id` answers `invalid_request` with `adminError.healthPlacesInvalid`. No approval is needed: only Phoenix's own record changes.

## Approval messages {#approval-messages}

Approving a fix answers `conflict` with `adminError.approvalHealthEnding` when your Health access ends too soon to start it safely.
