---
{ "id": "topic.healthAccess", "title": "健康访问如何运作", "parent": "workspace.health", "order": 7, "keywords": ["授权", "同意", "健康访问", "健康检查智能体"], "sectionKeywords": { "reach": ["读取", "修复", "批准", "当前扫描", "安全检查", "用户", "令牌", "YAML"], "limits": ["2 分钟", "较慢的修复", "重启", "管理员", "取消修复", "其他管理员"], "kill-switch": ["紧急停止开关", "停止扫描"] } }
---
健康检查智能体需要健康访问才能读取家中信息并提出修复方案。它持续一小时，除非您延长它，并且只对同意它的管理员有效。

相关：[健康访问](guide:window.healthSummary#access)

## 智能体能接触什么 {#reach}

智能体只能修复当前扫描的发现，并且只用每个发现自己的修复方式，每项修复都会等待您的审批。

安全检查会读取用户、登录会话、令牌和 Phoenix 自身的密钥。如果不想让扫描接触这些内容，请在[{{label:settings.healthLabel}}](guide:window.settingsHealth#security)中禁用安全检查。“{{label:health.sectionTidy}}”类别仍会读取您的 YAML 文件，以找出没有任何地方使用的辅助元素和脚本。

智能体也可以读取您的 YAML 文件（`secrets.yaml` 除外），以解释 YAML 发现项或为其提出修复。Phoenix 会遮盖名称表明是密码或密钥的值。

## 何时结束 {#limits}

修复至少需要剩余 2 分钟的健康访问，较慢的修复需要更多时间。如果您在剩余时间更少时批准修复，Phoenix 会取消它，而不是运行它。

其他管理员各自开始自己的健康访问。Home Assistant 重启不会结束您的访问，但如果您不再是管理员，它会提前结束。它结束时，Phoenix 会取消仍在等待审批的修复。

## 紧急停止开关开启时 {#kill-switch}

[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)开启时，您无法扫描、重新开启或延长健康访问、使用 **{{label:health.toolAsk}}**、重新检查发现、翻译审阅或将修复加入审批队列。开启该开关会停止正在运行的扫描，并结束所有健康访问。
