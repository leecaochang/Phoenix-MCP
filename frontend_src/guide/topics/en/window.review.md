---
{ "id": "window.review", "title": "{{label:workspace.review}}", "parent": "workspace.approvals", "order": 2, "keywords": ["diff", "compare", "decide"], "sectionKeywords": { "health-plan": ["plan", "Health Checkup", "several fixes", "switch", "divider"], "value": ["password", "secret", "typed value"], "reject": ["reason", "deny request"], "change": ["before", "after", "preview", "code editor", "side by side", "used by", "relationships", "delete"] }, "covers": ["frontend_src/views/ApprovalsView.tsx", "frontend_src/components/ApprovalChange.tsx", "frontend_src/components/ActionPreview.tsx", "frontend_src/components/DetailParts.tsx", "frontend_src/components/DiffView.tsx", "custom_components/phoenix_mcp/admin/approvals.py", "frontend_src/components/DashboardPreview.tsx", "frontend_src/utils/approval_reason.ts", "frontend_src/utils/approval_reason_draft.ts", "frontend_src/utils/approval_summary.ts", "frontend_src/utils/approval_text.ts", "frontend_src/utils/stored_text.ts", "frontend_src/utils.ts", "frontend_src/ui/split.tsx", "custom_components/phoenix_mcp/approval_secret.py"] }
---
See what the selected request would change, so you can decide. A decided request stays in {{label:workspace.review}}, with its outcome.

## Time left {#context}

The access key that asked is named above the title. The box under the title shows the request's status. For a pending request, it also shows the time left before the request expires and what approving does. Once decided, it says how the request ended.

You can't approve an expired request. Only **{{label:approvals.rejectExpired}}** is available, and it closes the request as expired. Phoenix also closes it on its own within five minutes.

## {{label:approvals.approve}} {#approve}

Runs the request, straight away and without asking again. Phoenix first checks that the key and sign-in behind the request are still valid. It also checks that the capability isn't set to {{label:caps.modeDeny}} and the kill switch is off. If a check fails, the request closes without running.

If the action fails, the request ends as failed, and you can't approve it again. If you still want the change, ask the agent to try again.

Actions on devices can't be undone. To undo most configuration changes, restore the earlier version from [{{label:shell.tabChanges}}](guide:topic.configurationHistory#restore).

Related: [What happens when you approve](guide:topic.approvalLifecycle#approve)

### Requests that need a value {{pro}} {#value}

Some requests need a value the agent never sees, such as a password. Enter it in the box, then select **{{label:approvals.approve}}**. Phoenix doesn't keep the value, so a new request asks for it again.

Approve each of these requests by itself, in this window. You can't add it to a batch or approve it from [{{label:agentchat.title}}](guide:window.agentChat#approvals).

## {{label:approvals.reject}} {#reject}

Asks the agent to change the request, or refuses it. A message box opens in place of {{label:approvals.approve}} and {{label:approvals.reject}}.

- To modify, type what you want changed, then select **{{label:approvals.modify}}**. The agent reads your message and proposes again. The request you asked to modify then shows as {{label:approvals.statusModification}}.
- To reject, leave the box empty and select **{{label:approvals.confirmReject}}**. Phoenix tells the agent to ask you how to continue.

Whether you modify or reject, the request doesn't run. In the box, pressing Enter does the same as **{{label:approvals.modify}}** or **{{label:approvals.confirmReject}}**. To back out, select **{{label:common.cancel}}**. An expired request has only **{{label:approvals.rejectExpired}}**, which closes it straight away.

When the agent proposes again in the same {{label:agentchat.title}} reply, this window shows the new request. For this, keep {{label:shell.tabApprovals}} open with {{label:approvals.show}} set to {{label:approvals.tabPending}} or {{label:approvals.scopeAll}}. If you select another request before the new one arrives, this window stays on your selection.

## A Health plan {#health-plan}

When the Health agent proposes several fixes in one answer, {{label:workspace.review}} shows the selected fix on the left and the whole plan on the right. Drag the divider to give either side more room. In a narrow window, the plan sits below the fix.

Turn off the switch beside any fix you don't want, then select **{{label:approvals.planApproveName}}** at the top of the plan. The fixes you leave on run one after another, and a fix that fails doesn't stop the rest. Phoenix rejects the fixes you turned off, with the reason "{{label:approvals.planLeftOut}}".

Some fixes never join a plan, such as a firmware update or a restart. Each waits as a request of its own.

## The change {#change}

How the change is shown depends on what the request does:

- Configuration and YAML: {{label:common.before}} and {{label:common.after}} side by side. Switch between **{{label:changes.lineViewShort}}** and **{{label:changes.codeEditorShort}}**, or stack the two sides. In Pro, {{label:common.after}} also shows each file that a YAML change newly loads.
- Dashboards, cards, and the Energy dashboard: **{{label:common.diff}}** or **{{label:common.preview}}**. **{{label:common.preview}}** runs your cards with your access, but you can't click them. Requests open on whichever you last chose, and on **{{label:common.preview}}** at first.
- One card changed, even deep inside another card: **{{label:common.preview}}** draws the whole outer card, with **{{label:common.before}}** and **{{label:common.after}}**.
- Several cards changed: select one in the row of buttons. If the preview leaves out any changes, a note says so, and **{{label:common.diff}}** shows them.
- Actions on devices: the action, its targets, and what the guardrails allow, hold, or refuse. If the action includes a [web address outside your home](guide:topic.approvalOnAllow#web-addresses), {{label:workspace.review}} names the website above the action's details.
- Deletes, renames, helpers, integrations, and other system actions: why the request needs your approval and what happens. {{label:workspace.review}} also lists what uses the item and which Phoenix settings refer to it. Unfold **{{label:approvals.previewAllDetails}}** to see everything.
- One registry change on many entities: each entity with its own before and after, and the verdict of any guardrail that holds it. When you approve, Phoenix checks each entity again and skips any that no longer pass.
- Removing to-do items: each item with its status, and a warning that removal is permanent.

If guardrails checked the request, their verdict appears as a collapsed line, such as **{{label:approvals.rulesFold}}: {{label:approvals.rulesAllowed}}**. Unfold it to see why.

Before a dashboard change reaches you, Phoenix tests its new templates. If a template takes too long or goes over a limit, or the test itself fails, Phoenix refuses the change.

If a card contains a Jinja template, the preview shows its configuration as text instead of drawing it. It does the same for a button-card, apexcharts-card, decluttering-card, or streamline-card that uses a dashboard template.

Phoenix remembers your choices in this browser: {{label:changes.codeEditorShort}} or {{label:changes.lineViewShort}}, stacked or side by side, and {{label:common.diff}} or {{label:common.preview}}. {{label:shell.tabChanges}} uses the same choices.

## Stepping through requests {#step}

Use **{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** to move through the list without leaving {{label:workspace.review}}.
