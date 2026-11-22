---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["证据", "电池图表", "修复"], "sectionKeywords": { "evidence": ["电池", "图表", "剩余天数"], "actions": ["询问", "忽略", "再次检查", "打开"] } }
---
单个发现：哪里出了问题、从何时开始，以及你可以采取的措施。

## 证据 {#evidence}

详细信息取决于问题：失败集成背后的设备、一段日志摘录，或待处理更新的版本。

电池会显示过去 90 天的电量，以及一条虚线，标出其趋势到达耗尽电量的位置。将鼠标悬停在图表上，或聚焦图表后使用方向键，即可读取某一天的数值。以大幅阶梯方式报告、或会充电再放电的电池不显示预测。

## 操作 {#actions}

- **{{label:health.askAgent}}** 将该发现发送给健康代理，由其提出修复方案。当 Phoenix 无法修复该发现时，此按钮变为 **{{label:health.askExplain}}**。
- **{{label:health.openInHa}}** 在 Home Assistant 中打开该项目。
- **{{label:health.checkAgain}}** 再次扫描此发现所在的部分。需要你的健康访问权限。
- **{{label:health.ignore}}** 为每位管理员隐藏该发现：直到它发生变化、7 天，或直到你再次显示它。

关于 MESA 禁止的设备的发现不会交给代理。请自行修复。

已批准的修复运行后，Phoenix 会再次检查该发现。只有问题消失后才显示 **{{label:health.statusFixed}}**。固件更新在设备重启期间最多观察 10 分钟。
