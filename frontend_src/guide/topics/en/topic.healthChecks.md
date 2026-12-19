---
{"id": "topic.healthChecks", "title": "Maintenance Checks", "parent": "workspace.health", "order": 10, "keywords": ["finding types", "checks"], "sectionKeywords": {"integration-failed": ["setup failed", "not loaded", "reinstall", "missing files"], "host": ["memory", "processor", "CPU", "temperature", "System Monitor", "swap", "disk wear", "eMMC", "NVMe", "pressure", "PSI", "UPS", "NUT", "open files", "media", "share"], "backups": ["backup", "automatic backups", "network share", "Home Assistant Cloud", "snapshot"], "updates": ["release notes", "not read", "outside lookups", "OSV", "vulnerability", "backward-incompatible", "breaking update", "patch release", "removed repositories", "HACS"], "broken-references": ["broken reference", "missing entity", "custom card", "group", "remove missing members"], "control-paths": ["cause", "automations", "conflict", "work against each other", "redundant"], "tidy-ups": ["tidy-up", "no area", "no entities", "empty device", "device class", "unused helper", "unused script", "theme", "voice", "Assist", "alias", "same name", "duplicate name"], "ha-repairs": ["country", "currency", "unit system", "imperial"], "automations": ["automation", "idle", "trigger", "condition", "sunset", "schedule"], "batteries": ["battery", "dashed line", "draining", "empty level"], "slow-start": ["startup time", "slow start", "setup time", "restart", "integration startup"], "database": ["database", "recorder", "database size", "storage", "rows", "stop recording", "exclude"], "offline-devices": ["offline", "unavailable", "hub", "REST", "command line", "no device"], "reported-problems": ["problem sensor", "smoke", "carbon monoxide", "gas", "leak", "water", "tamper", "jammed", "lock", "alarm", "siren", "vacuum", "lawn mower", "stuck", "opening", "closing"]}}
---
Most findings say what's wrong and how to fix it. The findings on this page need more context before you act on them.

## {{label:health.sectionUpdates}} {#updates}

During a scan, Phoenix asks Home Assistant for the release notes of up to 20 pending updates, whether or not you have a decision account. Home Assistant might download them from the update's source, such as GitHub.

If you set up a [decision account](guide:window.settingsProviders#decision-provider), Phoenix sends the release notes to it. If the update might break something, Phoenix ranks the update {{label:health.severityHigh}}.

If Phoenix can't read an update's release notes, the finding says so. That happens with Home Assistant Core while {{label:health.sectionOutside}} is off. Read the notes yourself before you install the update.

With [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) on, Phoenix reads Home Assistant Core's release notes on the Home Assistant website and lists the backward-incompatible changes for integrations you use. If it finds any, the update ranks {{label:health.severityHigh}}. A patch release of the version you run has only bug fixes, so Phoenix lists no backward-incompatible changes for it.

With {{label:health.sectionOutside}} on, Phoenix also checks the packages your custom integrations use, and the packages those pull in, for known vulnerabilities. The finding names the version that fixes them.

A vulnerability ranks {{label:health.severityHigh}} only when Home Assistant is reachable from outside your home and an attacker can use the flaw over the network. Otherwise it ranks {{label:health.severityMedium}}, and the finding says why.

If Home Assistant Core is 4 or more months behind the newest release, its update ranks {{label:health.severityMedium}}. At 6 months it ranks {{label:health.severityHigh}}. If no update entity offers Core's update, as in a container install, Phoenix counts the months from today's date.

If one of those packages is known malware, the finding ranks {{label:health.severityHigh}} and lists the malware advisory first. Updating the package doesn't help. Follow the steps in the finding, which end with changing the passwords and tokens that Home Assistant holds.

The same lookups check custom integrations you installed by hand against the HACS list of removed repositories. The Marketplace already checks the ones it installed. Phoenix finds each integration's repository through the GitHub link in its manifest. If the manifest has no such link, Phoenix lists that integration as {{label:health.coverageNotCheckedLabel}}.

## {{label:health.sectionRepairs}} {#ha-repairs}

Phoenix lists the repairs that Home Assistant shows in **Settings**, with the same wording. It leaves out repairs that other health-check integrations raise, and checks for those problems itself. If another finding already covers a repair, such as a failed automatic backup, Phoenix doesn't list the repair again.

A repair that asks you to restart Home Assistant starts as {{label:health.severityLow}}, and so does a host that's waiting for a reboot. After a day, both become {{label:health.severityMedium}}. If you put off the host's reboot in Home Assistant, Phoenix doesn't report it.

In [Phoenix MCP Pro](guide:topic.pro), three of them get a fix that waits for your approval:

- No country set: **{{label:health.setCountry}}** fills it in from your time zone.
- A currency that's no longer in use: **{{label:health.setCurrency}}** switches to your country's currency.
- The imperial unit system in `configuration.yaml`: **{{label:health.useUsCustomary}}** replaces it. Home Assistant already converts imperial to US customary, so nothing you see changes.

Pro fixes these only when there's one clear value. With a time zone such as UTC, or a country with more than one currency, you change the setting yourself.

## {{label:health.sectionReferences}} {#broken-references}

If an automation, a dashboard card, or anything else points at a missing entity, the finding lists it. For a dashboard, it also shows where each one is: the view, the section, the card, and the entry in the card. If Home Assistant has a record of the removal, the finding says when each entity was removed.

For each missing entity, the [review](guide:topic.healthReview) proposes the entity that now does the same job, or says it can't tell. It picks from entities of the same or a related kind whose IDs share words with the old ID, such as `switch.garden_pump_zb` for `switch.garden_pump`.

If Phoenix can't read the Health model's review, the [decision provider](guide:window.settingsProviders#decision-provider) picks the entity instead, but only for the 30 most severe findings.

If neither gives an answer, the finding suggests only a close match. That's an entity that keeps every word of the old ID and adds only a word such as `zb` or a number. If more than one fits, or none does, the agent asks you what to use.

Phoenix can't be sure a reference inside a custom card is broken, because a custom card's fields aren't always entity IDs.

In automations and scripts, Phoenix also reports:

- Devices, areas, floors, and labels that no longer exist.
- Actions Home Assistant doesn't have, unless their integration failed to start.
- Actions that name an integration entry that no longer exists, such as the action that reloads an integration.
- Entities an action doesn't apply to or doesn't support.
- Trigger IDs that no trigger in the automation has.
- Device IDs that Home Assistant split into one device per integration. These still work for now, so the finding ranks {{label:health.severityLow}}.
- Event triggers that wait for a split device's old ID. They never fire, so that finding ranks {{label:health.severityHigh}}.
- Event triggers that wait for a user account that no longer exists.
- States an entity can't be in, such as `On` for a switch or an option that a select doesn't offer. Phoenix checks only entities with a fixed set of states, so it doesn't judge a sensor's value.
- Attributes an entity doesn't have. Phoenix reports one only if the entity's recorded history shows at least two different states and none of them has the attribute.

Template helpers and template entities in YAML get the same checks for entities, devices, areas, floors, labels, and actions.

Phoenix checks an entity ID written as a template only when the template always gives the same ID, such as `{{ 'light.' ~ 'porch' }}`. It doesn't check a template that depends on a state or a variable.

Phoenix reports a template sensor with the state class `total_increasing` if it counts a missing source as 0, such as with `float(0)`. When the source comes back, Home Assistant adds the whole total to your energy statistics again. Give the sensor an availability template, such as `{{ has_value('sensor.meter') }}`.

In templates, Phoenix also reports functions that don't exist, such as `state()` instead of `states()`. In automations that aren't made from a blueprint, Phoenix also reports names that nothing sets, such as `off` without quotes. Phoenix doesn't report a name that you check with `is defined` or give a `default`.

On dashboards, Phoenix reports:

- Devices, areas, floors, labels, and user accounts that no longer exist.
- Links to views that no longer exist on that dashboard.
- Actions Home Assistant doesn't have.
- Themes that aren't installed.
- Entity IDs written with capital letters.
- `mdi:` icons that the built-in icon set doesn't have.

In a custom card, Phoenix checks only the tap, hold, and double-tap actions.

Outside automations, scripts, and dashboards, Phoenix also reports:

- Voice assistants that use a removed speech or conversation engine.
- An Energy dashboard that uses removed sensors or forecasts.
- Dashboard resources whose file is gone, or that load one card from two addresses.
- People who follow a removed device tracker.
- Alerts that watch a removed entity or use a removed notify action.
- Notify groups that send to a removed notify action.
- Helpers set up in YAML that read a removed entity.
- Areas whose temperature or humidity sensor was removed.
- `customize:` entries for removed entities.
- Entities, areas, floors, labels, and scripts with an `mdi:` icon that the built-in icon set doesn't have.

Remove a dashboard resource in **Settings** > **Dashboards** > **Resources**, or with [{{label:health.removeResource}}](#yaml-repairs) in Phoenix MCP Pro.

The agent can fix the dashboard findings too. It can point a broken reference at an area, device, view, action, theme, or icon that exists. It can lowercase a capitalized entity ID and remove a deleted user from a list. It can remove a theme, icon, or link whose target is gone. It never removes a card, view, or section.

Phoenix also checks dashboards that you set up in YAML. The agent can't change their files, so the finding names the file to change by hand.

The agent fixes a Template helper through the helper's own settings.

For an entity whose icon doesn't exist, select **{{label:health.clearIcon}}**. Change the icon of an area, floor, or label in its settings in Home Assistant.

### YAML repairs {{pro}} {#yaml-repairs}

**{{label:health.removeMissingMembers}}** also repairs a group written in YAML. After you approve, Phoenix removes the missing entities from the group and reloads groups. Pro can also fix broken references in an automation, script, or scene in a file that `configuration.yaml` includes.

In Pro, the agent can fix a mistake or a broken reference in the templates that set an entity's state and attributes in a YAML `template:` entry. The entry must be in `configuration.yaml` or the one file it includes for templates.

The agent changes only the text at the spot the finding names. After you approve, Phoenix reloads templates.

If the entry names an entity, device, area, floor, or label that no longer exists, select **{{label:health.chooseReplacement}}**, then choose what to use instead. Check your choice before you approve. If an action in the entry used the missing item, it will control the one you chose.

If a device trigger, condition, or action names a device that's gone, edit it by hand. Its type and options belong to the old device, so Phoenix doesn't offer a replacement.

Use **{{label:health.removeEntries}}** to clean up `customize:` after you delete entities. **{{label:health.removeMissingMembers}}** also fixes a notify group that still lists a notify action that no longer exists. Both edit `configuration.yaml`, or the file that `configuration.yaml` includes for these settings. Neither runs until you approve.

Use **{{label:health.removeMissingNotifiers}}** when an alert still lists notify actions that you deleted. Home Assistant applies the change after a restart. {{label:agentchat.title}} offers the restart.

If every notify action of the alert is gone, Phoenix doesn't offer **{{label:health.removeMissingNotifiers}}**. Edit the alert in YAML to name a new notify action.

Use **{{label:health.removeMissingSources}}** when a min/max or group helper set up in YAML still lists deleted entities. If every entity the helper reads is gone, choose a replacement instead.

If the entity an alert watches is gone, select **{{label:health.chooseReplacement}}**. Do the same when a helper set up in YAML, such as a derivative or a utility meter, reads an entity that's gone.

Select an entity from the list, which shows entities of the same type with the closest names first. Then select **{{label:health.replace}}** and approve the change. The agent can't make this choice.

Home Assistant can't reload some helpers, such as a utility meter. It applies the change after a restart, and {{label:agentchat.title}} offers the restart.

A replacement covers one missing entity. If the helper reads another one that's gone, run a new checkup, then choose its replacement.

**{{label:health.removeResource}}** removes a dashboard resource whose file is gone. When two resources load the same card, it removes one and keeps the one the Marketplace updates.

## {{label:health.sectionControl}} {#control-paths}

The [review](guide:topic.healthReview#automations) reports this finding when automations work against each other on one device or repeat each other at the same time. Phoenix traces each automation's path to the device: directly, through a scene or script, or by targeting an area, floor, label, or device.

For example, if one automation turns a light on at sunset and another turns it off at sunset, they conflict. Turning it on at one time and off at another is normal.

Scenes and scripts you run yourself, from a dashboard or by voice, count too. If an automation keeps undoing one of them soon after, for example every few minutes or on motion, that's a conflict. An automation that turns its devices off at a fixed bedtime isn't.

Phoenix also checks the past 10 days of history for an automation that puts back another automation's change within 10 minutes. If that has happened at least 10 times and still happens, the finding shows which automation made each change, which put it back, and how often.

If the review judges that one automation is meant to interrupt the other, such as an alert that flashes a light, the finding goes under {{label:health.verdictExpected}}. The review doesn't report an ordinary pair, such as a motion light and the automation that turns it off again.

Under {{label:health.evidenceDrivers}}, the finding lists the automations, scenes, and scripts involved. The review says what each one does and when. Select a name to open it in Home Assistant and fix the problem there.

## {{label:health.sectionTemplates}} {#templates}

Phoenix reads the templates in automations, scripts, and Template helpers without running them. It reports three mistakes that Home Assistant accepts without an error:

- A state treated as a number. A state is always text, so comparing `states('sensor.temperature')` with `20` is never true. Convert it first with `| float(0)`.
- A template condition that's never true. Home Assistant counts a template condition as true only when it gives `true`. Plain text other than `true`, a template inside quotes, or a template that gives `on` is always false.
- A function a trigger can't use. Trigger variables and some trigger fields can't use functions such as `states()` and `now()`. Using one there causes an error.

For an automation or script you edit in Home Assistant, select **{{label:health.toolAsk}}** and the agent proposes a fix.

## {{label:health.sectionTidy}} {#tidy-ups}

Each tidy-up names the one change that fixes it.

If a device has no area, Home Assistant leaves it out of area commands, cards, and voice requests. The agent moves it into an area its name suggests, or asks you which area to use.

If a device has no entities, not even disabled ones, it does nothing in Home Assistant. It's usually left over from removing or re-pairing a device. If the device's integration can remove devices, select **{{label:health.removeOne}}** and approve the request.

Phoenix skips hubs, devices with child devices, and devices whose integration isn't running. It also skips a device that is the only one in its integration entry when that entry has no entities. Some integrations only provide actions.

If a guardrail other than {{label:rules.modeAllow}} applies to the device, remove the device in Home Assistant instead. A device with no entities can't wait for your approval, so the guardrail refuses the removal.

If a sensor has a unit but no device class, Home Assistant can't show its value in another unit. The agent sets one of the device classes that unit allows, and changes nothing else.

If entities you expose to Assist share a name or alias, a voice command with that name can fail. Phoenix reports such entities when they're in the same area or have no area. The type of entity doesn't matter, so Phoenix also reports a light and a sensor with the same name.

Phoenix doesn't report a name shared across areas, because Assist picks the entity in the same area as your voice device. It also doesn't report sensors of one device that share a name, such as a battery's level and its low battery warning.

This check runs only if you have a voice device or used Assist in the last 30 days.

A helper or script you made counts as unused when all of these are true:

- It's more than 30 days old.
- Nothing in Home Assistant refers to it.
- Assist can't use it.
- It hasn't changed or run for the number of days in [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds).

If history is shorter than that, Phoenix looks as far back as history goes, but it needs at least a week of it.

For a helper, the day count is how far back Phoenix could look, so the finding says at least that many days. A script that has never run says at least too. For a script that has run, the count is the days since its last run.

If a script or helper is gone but Home Assistant still lists its entity, Phoenix reports a leftover entity instead. **{{label:health.removeOne}}** deletes only that entity.

To remove an unused helper or script, select **{{label:health.removeOne}}** and approve the request. If something outside Home Assistant uses it, select **{{label:health.ignore}}** instead.

Phoenix also reports these unused items:

- Custom integrations that nothing sets up.
- Blueprints that no automation or script uses.
- Areas with no devices or entities.
- Floors with no areas.
- Labels that nothing carries.

It skips any that a YAML file refers to, and any made or changed in the last two weeks. It also skips an area, floor, or label that a dashboard or an integration's settings name, and an integration that another custom integration installs as part of its own setup.

Phoenix counts an area, floor, or label as named only where its ID points at it, such as in a target or an area card. A name or comment that only uses the word doesn't count, such as an automation called "Laundry is finished".

Phoenix reports an unused example blueprint that came with Home Assistant too, and the finding says it's an example.

To remove an unused blueprint, area, floor, or label, select **{{label:health.removeOne}}** and approve the request. Before Phoenix deletes it, it checks again that nothing uses it. For a blueprint, Phoenix keeps a copy that you can restore.

If the Marketplace or HACS installed an unused custom integration, uninstall it there. If you installed it by hand, delete its folder from `custom_components`.

Phoenix MCP Pro can delete that folder for you: select **{{label:health.removeOne}}** and approve the request. Phoenix keeps no copy of the folder, so make sure you have a backup or can install the integration again.

If the default theme or the default dark theme no longer exists, Home Assistant falls back to its own theme. After you approve, **{{label:health.useDefaultTheme}}** sets Home Assistant's theme as the default, or clears the dark theme setting.

## {{label:health.sectionAutomations}} {#automations}

Phoenix reports an automation that hasn't run for the number of days in [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) only when its triggers don't explain why.

If every trigger is a working sensor that still reports, the automation is waiting, and Phoenix doesn't report it. A contact sensor on a door that seldom opens is one example.

Home Assistant marks an automation as triggered only when its conditions pass. So if its conditions stop it each time a scheduled trigger fires, such as at sunset or a set time, it's waiting too. For example, an automation might check at sunset whether a door was left open.

If a trigger sensor is unavailable, that trigger can't fire, and the finding names the sensor.

If an automation has never run, Phoenix reports it once it's more than 30 days old, whatever its triggers are. Setting **{{label:health.setAutomationIdle}}** to 0 doesn't stop that.

If Home Assistant doesn't know when an automation was created, Phoenix still reports it, but the finding leaves out how old it is.

Phoenix reports an automation or script that ended in an error in the past week. Phoenix counts an error only if no later run finished without one. An automation or script that has recovered isn't reported.

If an automation fails because a script it runs failed, the finding names that script and links to the script's own finding. Fix the script, not the automation. If you select **{{label:health.toolAsk}}** on either finding, the Health agent can propose a fix for the script.

## Integrations that can't start {#integration-failed}

Phoenix reports an integration that fails to start. Most get a fix that reloads the integration after you approve. For one that needs you to sign in again, the finding asks you to do that in Home Assistant.

If Home Assistant can't find or read an integration's files, reloading can't help. In [Phoenix MCP Pro](guide:topic.pro), **{{label:health.reinstallIntegration}}** downloads the installed version again, but only for an integration the Marketplace installed. Select it and approve the fix. {{label:agentchat.title}} then offers a restart, and Home Assistant loads the reinstalled files when it restarts.

## Slow starts {#slow-start}

When Home Assistant starts, it times each integration's setup. Phoenix reports an integration whose own setup takes 20 seconds or more, not counting time spent waiting for other integrations. It reports up to five integrations, slowest first, and ranks a finding {{label:health.severityLow}}, or {{label:health.severityMedium}} at 60 seconds or more.

The finding names the integration entry that took longest. For a custom integration, it also names the integration's version. If the integration logged warnings or errors, the finding includes them so the review can say why it was slow.

## {{label:health.sectionDatabase}} {#database}

Phoenix reports an entity that writes 1,000 or more rows a day to Home Assistant's database, on average over the [{{label:health.setDatabaseWindow}}](guide:window.settingsHealth#thresholds).

With Home Assistant 2026.12 or later, a size finding reports an entity whose history takes up at least 50 MB and 5% of the database. A size finding ranks {{label:health.severityLow}}, or {{label:health.severityMedium}} at 20% or more.

To fix either finding, leave the entity out of the Recorder. In [Phoenix MCP Pro](guide:topic.pro), after you approve, **{{label:health.stopRecording}}** adds the entity to the Recorder's excluded entities, and recording stops once Home Assistant restarts.

Phoenix MCP Pro can't make these repairs while the file holds a password or key, even in a comment, because it keeps no recovery copy of such a file. The finding then names the line to remove.

Phoenix also reports Home Assistant's default SQLite database once it's larger than 1,000 MB plus 2.5 MB for each entity. The finding shows how many days of history the Recorder keeps.

In [Phoenix MCP Pro](guide:topic.pro), **{{label:health.shortenHistory}}** sets that back to 10 days after you approve. It's offered only when YAML sets more than Home Assistant's default of 10 days. Home Assistant removes the older history in its first nightly purge after it restarts.

When a scan asks, Home Assistant measures how much space each entity takes and keeps these sizes for an hour. If the sizes aren't ready in time, that scan has no size findings. The next scan within the hour uses them.

On MySQL and MariaDB, the sizes are approximate. If the database can't report its table sizes, Phoenix reports no size findings.

## Energy {#energy}

If you use the Energy dashboard, Phoenix lists the devices that measure energy but aren't added to it. It shows how much each one measured in the past week. A device that measured nothing doesn't appear. Phoenix leaves out utility meters and other sensors that add up another sensor, because they aren't devices of their own.

When the finding lists one device, select **{{label:health.addToEnergy}}** to add it to the Energy dashboard as an individual device. When it lists several, ask the agent to add them. A solar or battery meter belongs in the energy settings as a source instead.

Phoenix also lists the devices that draw at least 5 W even in their quietest hour. For each device, Phoenix finds the lowest hourly average of each of the past seven full days and shows the middle one. It counts only days with at least 20 recorded hours and needs three of them.

Some of these devices need to stay on, such as a fridge or a router. Others might be on standby. A schedule or a smart plug can switch those off.

## Backups {#backups}

Phoenix reads Home Assistant's backup settings and its list of backups, including those on a network share or in the cloud. When Phoenix judges how old your backups are, it skips a backup that holds only apps, like the one Home Assistant makes before it updates an app.

If backups are old or missing, the finding says what to do. It also says whether automatic backups aren't set up, are turned off, or have stopped running.

If automatic backups have somewhere to go, select **{{label:health.backUpNow}}** and approve the request. Phoenix makes the backup with your Home Assistant backup settings. If the newest backup's location can't be reached, such as a network drive that's offline, the finding says so.

If every backup stays on the Home Assistant server, a separate {{label:health.severityLow}} finding suggests storing them elsewhere. Phoenix can't see backups made outside Home Assistant, such as NAS or virtual machine snapshots.

Home Assistant writes every backup to its own disk first, even when the backup goes somewhere else afterward. If the newest backup is larger than the free disk space, the next one fails and you get a {{label:health.severityHigh}} finding.

If scheduled automatic backups leave out your history or all of your apps, you get a {{label:health.severityLow}} finding for each. Phoenix doesn't report history kept in a database outside Home Assistant, such as MariaDB, because Home Assistant can't back it up.

## {{label:health.sectionSystem}} {#host}

Phoenix reads the past week of long-term statistics from the System Monitor integration. It checks memory use, processor use, processor temperature, and how long memory, the processor, or the disk held up work.

System Monitor's memory, processor, load, temperature, and pressure sensors are off by default. Turn them on to get these checks. Without them, Phoenix checks whether memory is nearly full during the checkup. It also checks whether memory or the disk held up work for at least 10% of the last five minutes.

Phoenix counts the hours of each condition separately over the past week. It reports a condition that adds up to at least 24 hours, or 6 hours for a hot processor:

- Memory nearly full: 90% or more in use, or memory holding everything up for at least 10% of an hour. At 95% or more for 24 hours, the finding ranks {{label:health.severityHigh}}.
- Busy processor: 90% or more in use, a 15-minute load of at least twice the number of cores, or the processor holding up work half the time.
- Hot processor: 80 °C or more for at least 6 hours.
- Slow disk: the disk holding everything up for at least 10% of an hour.

A memory finding lists the apps that used the most memory during the checkup. A busy processor finding lists those that used the processor most.

On Home Assistant OS with an eMMC or NVMe system disk, Phoenix also checks how much of its rated life the disk has used. At 80% or more, the finding ranks {{label:health.severityMedium}}, and at 100% it ranks {{label:health.severityHigh}}.

Other disks that System Monitor watches, such as `/media` or `/share`, are checked too. At 90% full or more, the finding ranks {{label:health.severityMedium}}, and at 95% it ranks {{label:health.severityHigh}}.

Phoenix reports low space on the disk that holds your configuration. A finding ranks {{label:health.severityMedium}} below 10% or 5 GB free and {{label:health.severityHigh}} below 5% or 2 GB free. It also says how large the database is and how much space the backups on that disk take.

If System Monitor's free space sensor for that disk is on, Phoenix also checks the sensor's last 30 days. If the disk would fill up within 60 days at that rate, you get a finding that says when, and it ranks {{label:health.severityMedium}} if that's within 14 days.

If a UPS set up through NUT or APC UPS Daemon runs on battery or asks for a new battery, Phoenix reports it.

If System Monitor counts a process's open files, Phoenix reports a count that grows through the week.

## {{label:health.sectionBatteries}} {#batteries}

Phoenix doesn't report a home battery as low, because it drains every day. A battery counts as a home battery if your Energy dashboard uses it or if it has a sensor for stored energy. A car that reports both stored energy and its location still gets a low battery finding.

A battery's chart has a dashed line that extends its trend to the level you set in [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds). If the battery starts draining faster, the line uses only the last week of readings.

A battery that charges and drains gets no dashed line. A battery that reports in large steps gets one only if its level never goes up.

Related: [Finding Charts](guide:topic.healthCharts#battery)

## {{label:health.sectionDevices}} {#offline-devices}

Phoenix reports a device when all of its entities have been unavailable for longer than [{{label:health.setOfflineGrace}}](guide:window.settingsHealth#thresholds). A device with a battery gets four times as long, because it reports less often.

If a hub is offline, its finding also lists the offline devices that connect through it. If every device of an integration is offline, you get one finding for the integration.

An offline device's finding lists what uses it: automations that are on, scripts, scenes, groups, dashboards, integrations, YAML files, and Assist. If nothing uses the device, the finding ranks one level lower. A safety device, such as a smoke alarm or a lock, keeps its rank.

If Phoenix can't read every place that could use the device, the finding says it can't tell and keeps its rank.

Some entities don't belong to a device, such as a REST or command line sensor. Phoenix reports one of these after it has been unavailable for a week. Phoenix skips helpers, because a helper is usually unavailable whenever the entity it reads from is unavailable.

Buttons, events, scenes, and phones are often unavailable when nothing is wrong, so Phoenix doesn't report them as offline.

## {{label:health.sectionProblems}} {#reported-problems}

Phoenix reports a sensor that's detecting smoke, carbon monoxide, gas, water, tampering, something unsafe, or another problem. It also reports a jammed lock, a triggered alarm panel, a siren that's still sounding, and a vacuum or lawn mower with an error.

Some status sensors, such as a network storage device's security status, list their own checks. If a sensor reports a problem and lists failing checks, the finding shows them under **{{label:health.evidenceFailingParts}}**. For a sensor that reports something unsafe or another problem, **{{label:health.sectionTodo}}** points you to the device's own app or settings, not the sensor.

If a lock, cover, valve, alarm panel, vacuum, or lawn mower takes more than an hour to change state, it counts as stuck. For example, it might still be opening, closing, locking, arming, or returning to its dock.

Each finding says how long the state has lasted, using up to 14 days of Home Assistant's history. Home Assistant keeps 10 days of history by default. If the state, or a device's time offline, started before the history begins, the finding says at least that many days.

For an entity the Recorder leaves out, the time counts from its last change, which a Home Assistant restart resets.

Phoenix also checks devices that a guardrail hides, but the agent can't see their findings.

Phoenix checks these states only when you start a scan, so it isn't an alarm system. To hear about smoke or a leak as it happens, use an automation or an alert.

Related: [{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
