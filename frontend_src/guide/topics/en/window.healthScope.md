---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["scope", "skip", "exclude", "turn off", "disable", "area", "label", "integration"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
Choose what the checkup looks at. Every area, label, integration, device, and entity listed here has a switch, and all of them start on. Every scan skips an item while its switch is off.

A device with no entities isn't listed. If a scan reports one you want to keep, select **{{label:health.ignore}}** on its finding.

Use the dropdown to choose what the list shows. Select a kind, such as **{{label:health.excludeAreas}}** or **{{label:health.excludeDevices}}**, to see only that kind. Select **{{label:health.excludeAll}}** to list every kind together, so one search finds any item. **{{label:health.scopeEnabled}}** shows only the items that are on, and **{{label:health.scopeDisabled}}** shows only those that are off and says how many there are.

When you disable an item, every scan also skips everything in it. That includes a device you later add to a disabled area, or give a disabled label. Disabling a hub also skips the devices that connect through it.

To skip entities by their ID, enter a pattern under **{{label:health.excludePatterns}}**, such as `sensor.docker_*`, and select **{{label:health.addPattern}}**. `*` matches any text and `?` matches one character. The pattern must match the whole entity ID.
