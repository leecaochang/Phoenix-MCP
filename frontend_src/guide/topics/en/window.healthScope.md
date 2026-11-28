---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["scope", "skip", "exclude", "turn off", "area", "label", "integration"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
Choose what the checkup looks at. Every area, label, integration, device, and entity has a switch here, and all of them start on. Every scan looks at an item while its switch is on, and skips the item once you turn the switch off.

Use the dropdown to choose what the list shows. Select a kind, such as **{{label:health.excludeAreas}}** or **{{label:health.excludeDevices}}**, to see only that kind. Select **{{label:health.excludeAll}}** to list every kind together, so one search finds any item. **{{label:health.scopeEnabled}}** shows only the items switched on, and **{{label:health.scopeDisabled}}** shows only those switched off, with their count.

When you turn an item off, every scan also skips everything that's in it at the time of the scan. If you later add a device to an area that's off, or give the device a label that's off, every scan skips it too.
