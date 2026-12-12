---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["范围", "跳过", "排除", "关闭", "区域", "标签", "集成"] }
---
选择检查要查看的内容。这里列出的每个区域、标签、集成、设备和实体都有一个开关，默认全部启用。开关关闭期间，每次扫描都会跳过该项目。

没有实体的设备不会列出。如果扫描报告了某个您想保留的此类设备，请在它的发现上选择 **{{label:health.ignore}}**。

用下拉列表选择列表显示的内容。选择一种类型，例如 **{{label:health.excludeAreas}}** 或 **{{label:health.excludeDevices}}**，只查看该类型。选择 **{{label:health.excludeAll}}** 会把所有类型一起列出，一次搜索就能找到任何项目。

**{{label:health.scopeEnabled}}** 只显示已启用的项目，**{{label:health.scopeDisabled}}** 只显示已禁用的项目及其数量。

禁用一个项目后，每次扫描也会跳过其中包含的所有内容。如果您之后把设备加入已禁用的区域，或给设备打上已禁用的标签，扫描也会跳过它。禁用一个集线器也会跳过通过它连接的设备。

要按 ID 跳过实体，请在 **{{label:health.excludePatterns}}** 下输入一个模式（例如 `sensor.docker_*`），然后选择 **{{label:health.addPattern}}**。`*` 匹配任意文本，`?` 匹配一个字符。模式必须匹配整个实体 ID。