---
{ "id": "window.guardrailList", "title": "{{label:workspace.guardrailList}}", "parent": "workspace.guardrails", "order": 0, "keywords": ["已设置的护栏", "列表", "摘要", "受限"], "covers": ["frontend_src/views/GuardrailListView.tsx", "frontend_src/shell/guardrails.tsx"] }
---
此窗口列出你设置过的每条护栏，不论它设在什么上。用它一眼看清你都设置了什么。

每行显示护栏设在什么上、它的名称和 ID，以及护栏本身。用该行的按钮更改护栏。要移除它，请选择{{label:rules.modeInherit}}，或再次选择当前按钮。该行会从表中消失，该项改为遵循它继承的护栏。

选择一行，即可在[{{label:workspace.guardrails}}](guide:window.guardrails)窗口中找到它，该窗口会把列表筛选为该项及其涵盖的所有内容。

相关：[适用哪条护栏](guide:window.guardrails#which-rule)
