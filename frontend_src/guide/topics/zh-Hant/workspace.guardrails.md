---
{ "id": "workspace.guardrails", "title": "護欄工作區", "order": 15, "keywords": ["護欄", "全域規則", "確認", "唯讀", "隱藏", "允許", "門鎖", "警報"], "covers": ["frontend_src/components/GuardrailBadge.tsx", "frontend_src/utils/guardrails.ts"] }
---
護欄適用於每個智慧體，不論它的存取金鑰允許什麼。把它用在少數沒有你同意、任何智慧體都不該變更的東西上，例如門鎖、警報控制面板，或要保持私密的攝影機。

- [{{label:workspace.guardrailList}}](guide:window.guardrailList)：只列出你設定過的護欄。
- [{{label:workspace.guardrails}}](guide:window.guardrails)：每個網域、分區、整合、裝置和實體，各有自己的護欄。
- [{{label:attention.title}}](guide:window.attention)：Phoenix 無法讀取護欄時會出現。

新安裝一開始有兩條護欄：門鎖和警報控制面板設為{{label:rules.modeConfirm}}。你可以像變更其他護欄一樣變更或移除它們。

{{label:accessKeys.permissionsTree}}決定一把金鑰能存取什麼。護欄只能讓它更嚴格。

相關：[權限如何決定](guide:topic.permissionResolution)、[{{label:shell.tabApprovals}}](guide:workspace.approvals)
