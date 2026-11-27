---
{ "id": "window.healthIgnored", "title": "{{label:health.ignoredTitle}}", "parent": "workspace.health", "order": 4, "keywords": ["隐藏", "忽略"] }
---
你或其他管理员隐藏的发现，以及每个发现保持隐藏多久。选择 **{{label:health.unignore}}** 可将其放回列表。

你以“{{label:health.ignoreUntilChanged}}”忽略的发现，会在问题发生变化时自动回来，例如电池电量进一步下降。

计算小时数或天数的发现（例如设备已离线多久）会随时间变化。如果你以 **{{label:health.ignoreUntilChanged}}** 忽略它，即使其他方面都没有变化，它也会在之后的扫描中回来。要让它保持隐藏，请改为选择 **{{label:health.ignoreSevenDays}}** 或 **{{label:health.ignoreAlways}}**。
