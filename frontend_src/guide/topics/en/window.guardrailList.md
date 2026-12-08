---
{ "id": "window.guardrailList", "title": "{{label:workspace.guardrailList}}", "parent": "workspace.guardrails", "order": 0, "keywords": ["guardrails set", "list", "summary", "restricted"], "covers": ["frontend_src/views/GuardrailListView.tsx", "frontend_src/shell/guardrails.tsx"] }
---
This window lists every guardrail you've set, whatever it's set on. Use it to see at a glance what you've set.

Each row shows what the guardrail is set on, its name and ID, and the guardrail itself. Change a guardrail with the row's buttons. To remove it, select {{label:rules.modeInherit}} or the active button again. The row leaves the table, and the item follows the guardrail it inherits.

Select a row to find it in the [{{label:workspace.guardrails}}](guide:window.guardrails) window, which filters its list to that item and everything it covers.

Related: [Which guardrail applies](guide:window.guardrails#which-rule)
