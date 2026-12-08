---
{ "id": "workspace.guardrails", "title": "护栏工作区", "order": 15, "keywords": ["护栏", "全局规则", "确认", "只读", "隐藏", "允许", "锁", "警报"], "covers": ["frontend_src/components/GuardrailBadge.tsx", "frontend_src/utils/guardrails.ts"] }
---
护栏适用于每个智能体，不论它的访问密钥允许什么。用它保护少数不经你同意任何智能体都不该更改的东西，例如锁、警报控制面板，或需要保持私密的摄像头。

- [{{label:workspace.guardrailList}}](guide:window.guardrailList)：只列出你设置过的护栏。
- [{{label:workspace.guardrails}}](guide:window.guardrails)：每个域、区域、集成、设备和实体，各有自己的护栏。
- [{{label:attention.title}}](guide:window.attention)：Phoenix 无法读取护栏时出现。

新安装有两条护栏：锁和警报控制面板设为{{label:rules.modeConfirm}}。你可以像其他护栏一样更改或移除它们。

{{label:accessKeys.permissionsTree}}决定一个密钥能触及什么。护栏只能让它更严格。

相关：[权限如何判定](guide:topic.permissionResolution)、[{{label:shell.tabApprovals}}](guide:workspace.approvals)
