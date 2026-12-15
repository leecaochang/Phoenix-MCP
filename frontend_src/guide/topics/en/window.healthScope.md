---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["scope", "skip", "exclude", "include", "area", "label", "integration"], "sectionKeywords": { "filter": ["filter", "narrow", "domain"] }, "covers": ["frontend_src/views/HealthScopeView.tsx", "frontend_src/utils/health_scope.ts"] }
---
Choose what the checkup looks at. The list shows your areas, labels, integrations, devices, and entities. All of them start as **{{label:health.scopeIncluded}}**. Select **{{label:health.scopeExcluded}}** on an item to skip it in every scan.

When you exclude an item, scans skip everything in it too. That includes a device you later add to an excluded area, or give an excluded label. Excluding a hub also skips the devices that connect through it.

Items skipped this way also show **{{label:health.scopeExcluded}}**, with the name of the item that excludes them. You can't change them on their own. To scan them again, include the item that excludes them.

A device with no entities isn't listed. If a scan reports a device like this and you want to keep the device, select **{{label:health.ignore}}** on its finding.

## {{label:selectBy.menu}} {#filter}

Narrow a long list to the items you want to check or change. Select **{{label:health.scopeExcluded}}** to review everything that scans skip.

To see one kind of item, such as **{{label:health.excludeLabels}}**, select it from **{{label:selectBy.menu}}**. Then select a label in the list beside it. The list shows that label and the devices and entities that have it. Areas, integrations, and devices work the same way. For entities, select a domain, such as `light`.
