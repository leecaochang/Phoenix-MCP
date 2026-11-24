---
{ "id": "window.review", "title": "{{label:workspace.review}}", "parent": "workspace.approvals", "order": 2, "keywords": ["diff", "compare", "decide"], "sectionKeywords": { "health-plan": ["plan", "Health Checkup", "several fixes", "tick"], "reject": ["reason", "deny request"], "change": ["before", "after", "preview", "code editor", "side by side", "used by", "relationships", "delete"] }, "covers": ["frontend_src/views/ApprovalsView.tsx", "frontend_src/components/ApprovalChange.tsx", "frontend_src/components/ActionPreview.tsx", "frontend_src/components/DiffView.tsx", "custom_components/phoenix_mcp/admin/approvals.py", "frontend_src/components/DashboardPreview.tsx", "frontend_src/utils/approval_reason.ts", "frontend_src/utils/approval_reason_draft.ts", "frontend_src/utils/approval_summary.ts", "frontend_src/utils/approval_text.ts", "frontend_src/utils.ts"] }
---
Shows what the selected request would change, so you can decide. A decided request stays in {{label:workspace.review}}, with its outcome.

## Time left {#context}

The line under the title shows the request's status, its access key, and for a pending request the time left before it expires. You can't approve an expired request. Only **{{label:approvals.reject}}** is available, and it closes the request as expired.

## {{label:approvals.approve}} {#approve}

Runs the request, straight away and without asking again. Phoenix first checks it's still allowed: the key must still be active, its capability not set to Deny, and the kill switch off. Otherwise the request closes without running.

If the action fails, the request ends as failed and isn't offered again. If you still want the change, ask the agent to try again.

Related: [What happens when you approve](guide:topic.approvalLifecycle#approve)

## {{label:approvals.reject}} {#reject}

Refuses the request. **{{label:approvals.reject}}** opens a box for an optional reason. The agent receives it and can adjust its next proposal. Press Enter or select **{{label:approvals.confirmReject}}** to reject, or **{{label:approvals.cancelReject}}** to back out.

The reason you're typing is shared with Agent Chat's {{label:agentchat.reject}} button.

## A Health plan {#health-plan}

When the Health agent proposes several fixes in one answer, {{label:workspace.review}} shows them together as a plan, each with a tick box.

Untick any fix you don't want, then select **{{label:approvals.planApproveName}}**. The ticked fixes run one after another, and one that fails doesn't stop the rest. The unticked ones are rejected with the reason "{{label:approvals.planLeftOut}}"

Some fixes never join a plan, such as a firmware update or a restart. Each waits as a request of its own.

## The change {#change}

How the change is shown depends on what the request does:

- Configuration and YAML: **{{label:common.before}}** and **{{label:common.after}}** side by side. Switch between **{{label:changes.lineViewShort}}** and **{{label:changes.codeEditorShort}}**, or stack the two sides.
- Dashboards, cards, and the Energy dashboard: **{{label:common.diff}}** or **{{label:common.preview}}**, which draws the result. Each request opens on **{{label:common.diff}}**. The preview runs the cards with your access, so choose it only for a change you trust.
- Actions on devices: the action, its targets, and what MESA allows, holds, or blocks.
- Deletes, renames, helpers, integrations, and other system actions: why the request needs your approval, what happens, what uses the item, and which Phoenix settings name it. Unfold **{{label:approvals.previewAllDetails}}** at the bottom to see everything.
- One registry change on many entities: each entity with its own before and after, and what MESA says about it. When you approve, Phoenix checks each entity again and skips any that no longer pass.
- Removing to-do items: each item with its status, and a warning that removal is permanent.

Phoenix first tries any new templates in a dashboard change. If one crashes, takes too long, or goes over a limit, the change never reaches you. The preview never runs a template: a card with one shows as its text.

Phoenix keeps your other view choices in this browser. Changes uses them too.

## Stepping through requests {#step}

**{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** move through the list without leaving Review.
