---
{ "id": "window.healthIgnored", "title": "{{label:health.ignoredTitle}}", "parent": "workspace.health", "order": 4, "keywords": ["隐藏", "忽略"] }
---
此窗口列出您或其他管理员忽略的发现，以及每个发现保持隐藏多久。选择 **{{label:health.unignore}}** 可将其放回列表。

您以“{{label:health.ignoreUntilChanged}}”忽略的发现，会在问题发生变化时自动回来，例如电池发现的严重程度升高。电池续航时间的估计值更新，本身不算变化。

问题只是持续得更久不算变化，除非它的严重程度升高。例如，离线设备在一天后会从“{{label:health.severityMedium}}”变为“{{label:health.severityHigh}}”，因此它的发现会再出现一次。

如果缺失的实体换成了另一个，就算变化，即使缺失实体的数量没变。
