---
{ "id": "window.healthIgnored", "title": "{{label:health.ignoredTitle}}", "parent": "workspace.health", "order": 4, "keywords": ["hidden", "ignore"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
The findings you or another administrator hid, and how long each stays hidden. Select **{{label:health.unignore}}** to put one back in the list.

A finding you ignored with {{label:health.ignoreUntilChanged}} comes back by itself when the problem changes, such as a battery that drops further.

A finding that counts hours or days, such as how long a device has been offline, changes as time passes. If you ignored it with **{{label:health.ignoreUntilChanged}}**, it comes back in a later scan, even if nothing else changed. To keep it hidden, select **{{label:health.ignoreSevenDays}}** or **{{label:health.ignoreAlways}}** instead.
