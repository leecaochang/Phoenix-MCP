---
{ "id": "window.guardrailList", "title": "{{label:workspace.guardrailList}}", "parent": "workspace.guardrails", "order": 0, "keywords": ["已設定的護欄", "清單", "摘要", "受限"], "covers": ["frontend_src/views/GuardrailListView.tsx", "frontend_src/shell/guardrails.tsx"] }
---
此視窗列出你設定過的每條護欄，不論設在什麼上面。用它一眼看出你設定了哪些護欄。

每一列顯示護欄設在什麼上面、它的名稱和 ID，以及護欄本身。用該列的按鈕變更護欄。要移除它，請選擇{{label:rules.modeInherit}}，或再選一次目前啟用的按鈕。該列會從表格中消失，這個項目改為沿用它所繼承的護欄。

選擇一列，就能在[{{label:workspace.guardrails}}](guide:window.guardrails)視窗中找到它，該視窗的清單會篩選到這個項目及其涵蓋的所有內容。

相關：[哪條護欄適用](guide:window.guardrails#which-rule)
