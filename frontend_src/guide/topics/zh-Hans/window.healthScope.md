---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["范围", "跳过", "排除", "关闭", "区域", "标签", "集成"] }
---
选择检查要查看的内容。每个区域、标签、集成、设备和实体在这里都有一个开关，默认全部开启。开关开启时，每次扫描都会查看该项目；关闭开关后，扫描会跳过它。

用下拉列表选择列表显示的内容。选择一种类型，例如 **{{label:health.excludeAreas}}** 或 **{{label:health.excludeDevices}}**，只查看该类型。选择 **{{label:health.excludeAll}}** 会把所有类型一起列出，一次搜索就能找到任何项目。

**{{label:health.scopeEnabled}}** 只显示已开启的项目，**{{label:health.scopeDisabled}}** 只显示已关闭的项目及其数量。

关闭一个项目后，每次扫描也会跳过扫描时其中包含的所有内容。如果你之后把设备加入已关闭的区域，或给设备打上已关闭的标签，扫描也会跳过它。
