---
{ "id": "workspace.guardrails", "title": "Guardrails Workspace", "order": 15, "keywords": ["guardrails", "global rules", "confirm", "read-only", "hide", "allow", "locks", "alarm"], "covers": ["frontend_src/components/GuardrailBadge.tsx", "frontend_src/utils/guardrails.ts"] }
---
Guardrails apply to every agent, whatever its access key allows. Use them for the few things no agent should change without you, such as locks, alarm panels, or a camera that should stay private.

- [{{label:workspace.guardrailList}}](guide:window.guardrailList): only the guardrails you've set.
- [{{label:workspace.guardrails}}](guide:window.guardrails): every domain, area, integration, device, and entity, each with its own guardrail.
- [{{label:attention.title}}](guide:window.attention): appears when Phoenix can't read the guardrails.

A new installation starts with two guardrails: locks and alarm panels are set to {{label:rules.modeConfirm}}. Change or remove them like any other.

The {{label:accessKeys.permissionsTree}} decides what one key can reach. A guardrail can only make that stricter.

Related: [How a permission is decided](guide:topic.permissionResolution), [{{label:shell.tabApprovals}}](guide:workspace.approvals)
