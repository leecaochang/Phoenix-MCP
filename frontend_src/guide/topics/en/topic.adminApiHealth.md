---
{ "id": "topic.adminApiHealth", "title": "Health Checkup Endpoints", "parent": "topic.adminApi", "order": 60, "keywords": ["health", "checkup", "scan", "findings", "grant", "ignore", "exclusions"], "sectionKeywords": { "grant": ["consent", "extend", "end", "expires_at", "healthNoGrant", "healthAdminOnly"], "scan": ["progress", "cancel", "instance_id", "model", "summary"], "report": ["findings", "coverage", "new", "resolved", "ignored", "fixable"], "finding": ["check", "series", "fixed", "remains", "projection", "restart", "queued_approval"], "ignores": ["until_changed", "seven_days", "always"], "verdicts": ["expected", "real", "verdict_by", "rule_severity", "triage", "healthVerdictInvalid"], "settings": ["battery_high_days", "sections"], "exclusions": ["areas", "labels", "integrations", "devices", "entities"], "places": ["usual sign-in places", "forget", "healthPlacesInvalid"], "translate": ["language", "translation", "healthTranslateFailed"] }, "covers": ["custom_components/phoenix_mcp/admin/health.py", "custom_components/phoenix_mcp/health/__init__.py", "custom_components/phoenix_mcp/health/agent.py", "custom_components/phoenix_mcp/health/battery.py", "custom_components/phoenix_mcp/health/context.py", "custom_components/phoenix_mcp/health/control.py", "custom_components/phoenix_mcp/health/fights.py", "custom_components/phoenix_mcp/health/findings.py", "custom_components/phoenix_mcp/health/voice_names.py", "custom_components/phoenix_mcp/health/fixes.py", "custom_components/phoenix_mcp/health/manager.py", "custom_components/phoenix_mcp/health/mesh.py", "custom_components/phoenix_mcp/health/plausible.py", "custom_components/phoenix_mcp/health/report.py", "custom_components/phoenix_mcp/health/scan.py", "custom_components/phoenix_mcp/health/scope.py", "custom_components/phoenix_mcp/health/sections.py", "custom_components/phoenix_mcp/health/host.py", "custom_components/phoenix_mcp/health/silence.py", "custom_components/phoenix_mcp/health/store.py", "custom_components/phoenix_mcp/health/summary.py", "custom_components/phoenix_mcp/health/tidy.py", "custom_components/phoenix_mcp/health/template_checks.py", "custom_components/phoenix_mcp/health/reference_checks.py", "custom_components/phoenix_mcp/health/dashboard_checks.py", "custom_components/phoenix_mcp/health/setting_references.py", "custom_components/phoenix_mcp/health/value_checks.py", "custom_components/phoenix_mcp/health/icons.py", "custom_components/phoenix_mcp/health/energy_checks.py", "custom_components/phoenix_mcp/health/custom_code.py", "custom_components/phoenix_mcp/health/triage.py", "custom_components/phoenix_mcp/health/dependents.py", "custom_components/phoenix_mcp/health/formats.py", "custom_components/phoenix_mcp/health/update_review.py", "custom_components/phoenix_mcp/health/unused.py", "custom_components/phoenix_mcp/health/theme.py", "custom_components/phoenix_mcp/health/security.py", "custom_components/phoenix_mcp/health/security_files.py", "custom_components/phoenix_mcp/health/security_fix.py", "custom_components/phoenix_mcp/health/webhook_fix.py", "custom_components/phoenix_mcp/health/outside.py", "custom_components/phoenix_mcp/health/geo.py", "custom_components/phoenix_mcp/health/apps.py", "custom_components/phoenix_mcp/health/core_changes.py", "custom_components/phoenix_mcp/health/frontend_code.py", "custom_components/phoenix_mcp/health/notices.py", "custom_components/phoenix_mcp/health/series.py", "custom_components/phoenix_mcp/health/model.py", "custom_components/phoenix_mcp/health/translate.py", "custom_components/phoenix_mcp/health/language.py"] }
---
These endpoints run the {{label:settings.healthLabel}}. It scans the whole home without changing anything and ranks what is wrong. You or an agent can then fix what it finds, one approval at a time. Signing in, the error body, and request bodies work as described in [Admin API](guide:topic.adminApi).

Every endpoint needs a Home Assistant administrator. While the {{label:settings.healthLabel}} is disabled, the grant, scan, `check`, `fix`, `fixes`, `restart`, places, and translation endpoints answer `conflict` with `adminError.healthDisabled`. `DELETE` on the report does the same. If Phoenix hasn't set up the {{label:settings.healthLabel}}, all of these answer `service_unavailable` with `adminError.healthUnavailable`.

While the {{label:settings.healthLabel}} is disabled, the report `GET` and the `series`, `notes`, ignores, verdicts, settings, and exclusions endpoints keep answering.

While the kill switch is on, these calls answer `503` with `service_unavailable` and `adminError.serviceDisabled`:

- `POST` on the grant, and extending it with `PATCH`
- `POST` on the scan
- `check`, `fix`, `fixes`, and `restart`
- `POST` on the translation
- `notes`, because an integration might fetch the notes from the internet

Turning the kill switch on also cancels a running scan, with `reason` `access_ended`, and ends all Health access. Everything else keeps working, such as reading the report, changing ignores and settings, forgetting sign-in places, clearing results, and ending access.

## Health access {#grant}

```
GET   /api/phoenix-mcp/admin/health/grant
POST  /api/phoenix-mcp/admin/health/grant
PATCH /api/phoenix-mcp/admin/health/grant
```

Health access lets the Health agent read the whole home, except what a guardrail hides, for one hour. It can change something only to fix a finding of the current scan, and every change waits for your approval.

`POST` records your consent and starts your access, and a second `POST` replaces it. `PATCH` with `{"action": "extend"}` adds an hour, up to eight hours after your consent. `PATCH` with `{"action": "end"}` ends your access now. When your access ends, Phoenix cancels any of its requests still waiting for approval.

Each answers `active`, `id`, `expires_at`, and `scan` (the running scan's progress, or `null`). If Home Assistant no longer lists you as an active administrator, `POST` answers `forbidden` with `adminError.healthAdminOnly`. Extending without access answers `conflict` with `adminError.healthNoGrant`, and an unknown `action` answers `invalid_request` with `adminError.healthActionInvalid`.

Each administrator starts their own access, which lasts through a Home Assistant restart until its time is up. If you stop being an administrator, your access ends.

## Scans {#scan}

```
GET    /api/phoenix-mcp/admin/health/scan
POST   /api/phoenix-mcp/admin/health/scan
DELETE /api/phoenix-mcp/admin/health/scan
```

`POST` starts a scan under your Health access. Only one scan runs at a time for the whole home, so a second `POST` answers with the running scan's progress.

When the scan ends, an AI model reviews the findings and writes a short summary. Phoenix uses the model chosen in the [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) settings. If none is chosen or its account is gone, it uses the `instance_id` and `model` you send. If neither works, `POST` answers `conflict` with `adminError.healthNoModel`, the scan doesn't start, and your Health access ends.

Send `language`, a panel language such as `zh-Hans`, to have the model write its reasons, causes, and summary in it. Without it, the model writes in English.

`GET` answers `running` and `progress`, which lists each section as `waiting`, `running`, `done`, `off`, `timed_out`, `failed`, or `cancelled`.

Only a scan that finishes replaces the last report. If you cancel a scan with `DELETE`, the AI model fails, or Health access ends, the scan stops and `progress` names the `reason`. If you cancel the scan or the model fails, Health access also ends.

## Report {#report}

```
GET    /api/phoenix-mcp/admin/health/report
DELETE /api/phoenix-mcp/admin/health/report
```

`GET` answers the last scan, which every administrator shares. It needs no Health access and works while the {{label:settings.healthLabel}} is disabled. `scan` includes the scan time and, in `coverage`, the result of each section. `summary` holds the model's text, and its `sent` field holds the scan data Phoenix sent the model.

`failure` says why the newest scan didn't finish, with its `reason` and time. It stays until a scan finishes or you clear the results. `providers` counts the AI provider accounts that are set up. A scan needs at least one.

`DELETE` clears every scan result for all administrators: findings, summary, review, and verdicts. Ignored findings, exclusions, and settings stay, and Phoenix cancels any fixes waiting for approval. While a scan runs, it answers `conflict` with `adminError.healthScanRunning`.

Each finding has a `ref`, `section`, `severity` (`high`, `medium`, `low`), `problem`, `name`, `params`, and either a `fix` or a `manual` reason.

`GET` answers the full text that Home Assistant shows now for a repair's `name` and `evidence.description`, and for a failed integration's `evidence.reason`. If you add `language`, such as `?language=de`, the text is in that language, or in English when Home Assistant has no translation.

If a repair's text mentions actions, `repair_actions` lists them. They look like entity IDs, such as `light.turn_on`, but they aren't entities.

After a Home Assistant restart, `GET` answers a repair's full English text kept at scan time until the integration raises the repair again.

Agents and the AI model read a stored copy of this text instead. The copy leaves out hidden entities, addresses, and paths, and shortens long text. If the stored name differs from `name`, `agent_name` holds the stored name.

Phoenix works out `ignored`, `new`, `fixable`, and `resolved` for you, where `resolved` lists findings that the last scan no longer found. Before the first scan, `GET` answers `"scan": null`.

`scan.triage` says who reviewed the findings: `by` is `model`, `decision`, or `null` for no one. It also holds `model`, `judged`, `unjudged`, and `causes`, where each cause has a `cause` and the `refs` it covers. `sent` holds what the model received.

In `sent`, a row with `count` stands for that many findings of one kind, with a few `examples`. `sent` also holds `calls` when the review took more than one call.

A reviewed finding has `verdict` (`expected`, `real`, `unsure`), `verdict_by` (`admin`, `model`, `decision`), and `triage`, the model's own answer. Its `severity` is the one the report shows, and `rule_severity` appears when the rules ranked it differently.

Findings in the `control` section come from the model alone. `scan.control_review` holds that `model`, the number of entities it `judged`, and `sent`, what the model received. When no model could review them, `coverage.control` is `skipped` with `reason` `no_model` or `model_answer`.

When the home has no Zigbee, Thread, Matter, or Z-Wave network to check, `coverage.radio` is `skipped` with `reason` `no_radio`.

`scan.language` is the language the model wrote in.

If the review has been translated into the `language` you add, `translation` holds that translation. It has `model`, and `texts` with each original text and its translation. `total` is the number of texts sent, and `kept` is the number whose translation kept every number, entity ID, and item name. `texts` leaves the others out, so show the original text.

## Translation {#translate}

```
POST   /api/phoenix-mcp/admin/health/translate
```

`POST` with `language` translates the last scan's reasons, causes, and summary into that panel language, using the same model as a scan. It needs your Health access and answers `translation`. Phoenix keeps the translation until the next scan. Asking again, or asking for the language the review is already in, sends nothing to the model.

It answers `conflict` with:

- `adminError.healthNoGrant` without Health access
- `adminError.healthScanRunning` while a scan runs
- `adminError.healthNoTextToTranslate` if the AI model wrote nothing for the last scan
- `adminError.healthNoModel` without a model

Before the first scan it answers `not_found` with `adminError.healthNothingToTranslate`. If the model fails, it answers `service_unavailable` with `adminError.healthTranslateFailed` and keeps nothing.

## One finding {#finding}

```
POST /api/phoenix-mcp/admin/health/findings/{ref}/check
POST /api/phoenix-mcp/admin/health/findings/{ref}/fix
POST /api/phoenix-mcp/admin/health/fixes
POST /api/phoenix-mcp/admin/health/restart
GET  /api/phoenix-mcp/admin/health/findings/{ref}/series
GET  /api/phoenix-mcp/admin/health/findings/{ref}/notes
```

`check` scans that finding's section again and answers `status`: `fixed` or `remains`. If the section is disabled or Phoenix can't read all of it, it answers `null` and keeps the status. It needs your Health access. An unknown `ref` answers `not_found` with `adminError.healthFindingNotFound`.

`series` answers the history behind a finding's chart. Its `kind` says which history it is:

- `battery`: the daily levels, the `projection` to the empty level, and `replacements`.
- `reading`, for a stuck reading or one outside the usual range: the readings as `points` with `unit`. For a reading outside the range, `limits` also gives the range's lowest and highest values.
- `availability`, for drop-outs or an offline device: the offline `spells` between `start` and `end`.
- `rate`, for an entity that fills the database: `points` with the `count` of states in each hour.

For a finding about a pending update, `notes` answers what Home Assistant shows before it installs the update. Phoenix reads these details when you ask. In the answer, `notes` is the release notes in Markdown, `url` is the release link, and `messages` lists the steps the update's integration asks for.

For any other finding, `notes` answers only its `ref`. Phoenix never stores the notes with the finding, so an agent that reads the finding doesn't see them.

`fix` queues a fix that needs no choices, under your Health access. Examples are mapping the Zigbee mesh, enabling Zigbee2MQTT's offline reporting, removing a left-over entity, and making the only stored Thread network preferred. With several stored Thread networks, the agent makes the choice.

`fix` answers `outcome` and the `approval_id` of the queued approval. `outcome` is `pending_approval` while the fix waits for approval. If the fix already waits, `fix` answers that approval's `approval_id` again instead of queuing a second one. The report lists the approval as the finding's `queued_approval`.

If Phoenix can't queue the fix, `fix` answers `conflict` with one of these keys:

- `adminError.healthFixHidden`: a guardrail hides the finding's device or entity.
- `adminError.healthFixNeedsAgent`: the finding has no fix, or its fix needs the Health agent, for example to make a choice.
- `adminError.healthFixChanged`: Phoenix couldn't prepare the fix, perhaps because the problem changed since the scan. Run `check` on the finding.
- `adminError.healthFixQueueFull`: your Health access already has as many requests waiting as it can hold. `message_params.max` gives that number.
- `adminError.healthFixRefused`: something else refused the fix, such as another guardrail or the finding's current state.

In Phoenix MCP Pro, some fixes write a replacement that you pick. Those fixes have `choose` set to `true` and list the replacements in `choices`. Send one of them as `choice` in the body.

Without a listed `choice`, or with a `choice` for a fix that has nothing to choose, `fix` answers `invalid_request` with `adminError.healthChoiceInvalid`. The agent can't send a choice.

`fixes` takes `refs`: findings of one kind that share a fix, such as left-over entities or devices with one suggested area. It queues that fix in as few approvals as the batch limit allows. It answers `queued`, which lists each approval with its `outcome`, `approval_id`, and `count`.

If `refs` isn't a list of one or more refs, `fixes` answers `invalid_request` with `adminError.healthRefsInvalid`. If the findings share no fix, it answers `conflict` with `adminError.healthGroupNoFix`. If any ref isn't in the current report, it queues nothing and answers `not_found` with `adminError.healthFindingNotFound`.

`restart` queues the restart that an approved fix left pending, for example after it reinstalled an integration. It needs your Health access. It answers `outcome` and `approval_id`.

If a restart already waits, `restart` answers that restart's `approval_id` again instead of queuing a second one. If no restart is pending, `restart` answers `conflict` with `adminError.healthNoRestartPending`. If Phoenix can't queue the restart, `restart` answers `conflict` with `adminError.healthFixQueueFull` or `adminError.healthFixRefused`, as `fix` does.

## Ignores {#ignores}

```
PUT    /api/phoenix-mcp/admin/health/ignores/{ref}
DELETE /api/phoenix-mcp/admin/health/ignores/{ref}
```

`PUT` with `mode` set to `until_changed`, `seven_days`, or `always` hides a finding for every administrator. `DELETE` brings it back. Any other mode answers `invalid_request` with `adminError.healthIgnoreModeInvalid`.

While an ignore is active, Phoenix refuses any fix for the finding. `fix` answers `conflict` with `adminError.healthFixRefused`, and `fixes` reports `denied` as the `outcome`.

After `DELETE`, Phoenix allows the fix again straight away. If the ignore ends on its own, Phoenix allows the fix again after the next scan, or when you start Health access again.

## Verdicts {#verdicts}

```
PUT    /api/phoenix-mcp/admin/health/verdicts/{ref}
DELETE /api/phoenix-mcp/admin/health/verdicts/{ref}
```

`PUT` with `verdict` set to `expected` or `real` overrules the review for every administrator. The finding's `severity` goes back to the one the rules gave. Any other verdict answers `invalid_request` with `adminError.healthVerdictInvalid`. An unknown finding, or one about an entity a guardrail hides, answers `not_found`.

`DELETE` removes the administrator's verdict, so the review's verdict applies again.

## Settings {#settings}

```
GET /api/phoenix-mcp/admin/health/settings
PUT /api/phoenix-mcp/admin/health/settings
```

These endpoints read and update the scan's ranking thresholds, the section switches in `sections`, and the Security Checkup switch in `security_enabled`. They also read and update the account and model chosen for scan reviews and the Health agent.

A `PUT` changes only the fields you send. A value outside its range, or of the wrong type, goes back to the default without an error. In `sections` and `security_enabled`, any value other than `false` enables the section. The `outside` section is the exception: only `true` enables it.

| Setting | Default | Range |
|---|---|---|
| `battery_high_days` | 14 | 1 to 365 |
| `battery_medium_days` | 60 | 1 to 730 |
| `battery_empty_level` | 10 | 0 to 50 |
| `offline_grace_minutes` | 60 | 5 to 10080 |
| `automation_idle_days` | 90 | 0 to 3650, 0 disables it |
| `database_window_days` | 1 | 1 or 7 |
| `sections` | Every section on except `outside` | `true` or `false` for each section name, and a name you leave out keeps its current switch |
| `security_enabled` | `true` | `true` or `false` |
| `instance_id` | empty | An AI provider account ID, or empty for the account {{label:shell.agentChat}} uses |
| `model` | empty | A model of that account, or empty for the account's default |

## Exclusions {#exclusions}

```
GET /api/phoenix-mcp/admin/health/exclusions
PUT /api/phoenix-mcp/admin/health/exclusions
```

`GET` and `PUT` use lists of `areas`, `labels`, `integrations`, `devices`, and `entities` that the scan skips. A `PUT` replaces all five lists, so send every list you want to keep. Exclusions follow current membership, so the scan also skips a device you add to an excluded area later.

## Usual sign-in places {#places}

```
GET /api/phoenix-mcp/admin/health/places
POST /api/phoenix-mcp/admin/health/places
```

`GET` lists each user's remembered public sign-in addresses in `users`, with `user_id`, `name`, and `places`. Each place has its `address` and when it was last `seen`. `learned` says whether the first scan has learned them yet.

While the Security Checkup and the `outside` section are on, a place might also have `location`, with its `country` code, `network` owner, and `asn`.

`POST` forgets places. Send `user_id` and `address` to forget one address, or `user_id` alone to forget all of that user's addresses. Send an empty body to forget every place and start learning again. `POST` answers with the updated list and the number of addresses removed in `forgotten`.

An `address` without a `user_id` answers `invalid_request` with `adminError.healthPlacesInvalid`. Forgetting needs no approval, because it changes only Phoenix's own record.

## Time left for approvals {#approval-messages}

If less than 2 minutes of your Health access remain, approving a fix answers `conflict` with `adminError.approvalHealthEnding`, and Phoenix cancels the request without running it.

Some fixes need more time left on your access before you can approve them:

- Mapping a Zigbee or Matter network, or reloading an integration: 7 minutes
- Enabling Zigbee2MQTT's offline reporting: 5 minutes
- A Z-Wave fix, a device re-interview, or a fix from Repairs: 4 minutes

Extend your access before you approve.
