---
{ "id": "topic.healthChecks", "title": "Maintenance Checks", "parent": "workspace.health", "order": 10, "keywords": ["finding types", "checks"], "sectionKeywords": { "updates": ["release notes", "not read", "outside lookups", "OSV", "vulnerability", "backward-incompatible", "breaking update", "patch release"], "broken-references": ["broken reference", "missing entity", "custom card"], "control-paths": ["driven by", "automations", "conflict", "work against each other"], "tidy-ups": ["tidy-up", "no area", "device class", "unused helper", "unused script"], "batteries": ["battery", "dashed line", "draining", "empty level"] } }
---
Most findings say what's wrong and how to fix it. Findings about updates, broken references, control paths, tidy-ups, and batteries need more context before you act on them.

## {{label:health.sectionUpdates}} {#updates}

With a [decision account](guide:window.settingsProviders#decision-provider) set up, Phoenix reads a pending update's release notes and ranks the update {{label:health.severityHigh}} if it might break something. If Phoenix can't read an update's release notes, as with Home Assistant Core while {{label:health.sectionOutside}} is off, the finding says so. Read them yourself before you install the update.

With [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) on, Phoenix reads Home Assistant Core's release notes on the Home Assistant website and lists the backward-incompatible changes for integrations you use. If it finds any, the update ranks {{label:health.severityHigh}}. A patch release of the version you run has only bug fixes, so Phoenix lists no backward-incompatible changes for it.

With {{label:health.sectionOutside}} on, Phoenix also checks the packages your custom integrations use for known vulnerabilities and names the version that fixes them.

## {{label:health.sectionReferences}} {#broken-references}

If an automation, a dashboard card, or anything else points at an entity that no longer exists, the finding lists the missing entities. It also lists similar entities that do exist, and for a dashboard, the card paths. If more than one similar entity fits, or none does, the agent asks you what to use.

Phoenix can't be sure a reference inside a custom card is broken, because a custom card's fields aren't always entity IDs.

## {{label:health.sectionControl}} {#control-paths}

This finding appears when automations that drive the same entity work against each other or repeat each other. It lists every automation that drives the entity, and the scenes and scripts that drive it when you run them yourself.

For each one, the finding shows what it does, when it runs, and any scene, script, or target it goes through. Fix the problem in those automations, scenes, or scripts.

## {{label:health.sectionTidy}} {#tidy-ups}

Each tidy-up names the one change that fixes it.

If a device has no area, Home Assistant leaves it out of area commands, cards, and voice requests. The agent moves it into an area its name suggests, or asks you which area to use.

If a sensor has a unit but no device class, Home Assistant can't show its value in another unit. The agent sets one of the device classes that unit allows, and changes nothing else.

A helper or script you made counts as unused when all of these are true:

- It's more than 30 days old
- Nothing in Home Assistant refers to it
- Assist can't use it
- It hasn't changed or run for the number of days in [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds)

If history is shorter than that, Phoenix looks as far back as history goes, but it needs at least a week of it.

To remove an unused helper or script, select **{{label:health.removeOne}}** and approve the request. If something outside Home Assistant uses it, select **{{label:health.ignore}}** instead.

## {{label:health.sectionBatteries}} {#batteries}

If a battery starts draining faster, the dashed line on its chart follows only the last week of readings.

A battery that charges and drains gets no dashed line. A battery that reports in large steps gets one only if its level never goes up.

Related: [{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
