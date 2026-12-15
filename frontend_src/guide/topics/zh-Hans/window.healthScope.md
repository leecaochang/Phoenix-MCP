---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["范围", "跳过", "排除", "关闭", "区域", "标签", "集成"] }
---
选择检查要查看的内容。列表显示您的区域、标签、集成、设备和实体，默认全部为 **{{label:health.scopeIncluded}}**。在某个项目上选择 **{{label:health.scopeExcluded}}**，每次扫描都会跳过它。

排除一个项目后，每次扫描也会跳过其中包含的所有内容。如果您之后把设备加入已排除的区域，或给设备打上已排除的标签，扫描也会跳过它。排除一个集线器也会跳过通过它连接的设备。

因此被一并排除的项目也会显示 **{{label:health.scopeExcluded}}**，并注明是哪个项目排除了它。您无法单独更改它。要重新扫描它，请重新包含排除它的那个项目。

没有实体的设备不会列出。如果扫描报告了某个您想保留的此类设备，请在它的发现上选择 **{{label:health.ignore}}**。

## {{label:selectBy.menu}} {#filter}

将长列表缩小到您要检查或更改的项目。选择 **{{label:health.scopeExcluded}}** 可查看扫描跳过的所有内容。

要只查看一种项目，请在 **{{label:selectBy.menu}}** 中选择该类型，例如 **{{label:health.excludeLabels}}**。然后在旁边的列表中选择一个标签，列表会显示该标签以及带有它的设备和实体。区域、集成和设备也是如此。对于实体，请选择一个域，例如 `light`。
