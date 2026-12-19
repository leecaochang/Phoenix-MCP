---
{ "id": "window.approvals", "title": "{{label:shell.tabApprovals}}", "parent": "workspace.approvals", "order": 1, "keywords": ["requests", "queue", "pending"], "sectionKeywords": { "select-multiple": ["batch", "approve all", "bulk"], "show": ["history", "filter", "approved", "rejected", "expired"] }, "covers": ["frontend_src/views/ApprovalsView.tsx", "frontend_src/shell/approvals.tsx"] }
---
This window lists the requests agents made and updates itself. Select one to see it in [{{label:workspace.review}}](guide:window.review).

## {{label:approvals.show}} {#show}

Which requests to list: **{{label:approvals.tabPending}}** (default), **{{label:approvals.tabHistory}}** for everything decided, **{{label:approvals.scopeAll}}**, or a single outcome. Your choice is kept in this browser.

If new requests arrive while you're looking at history, opening the workspace again switches back to {{label:approvals.tabPending}}.

## Search {#search}

Searches every request your {{label:approvals.show}} choice includes, by access key, OAuth app, tool, title, or reason.

## The list {#list}

Each row shows the request and its status, with the newest requests first. To show more columns, such as the access key, tool, and times, use the column header's menu. A request someone is approving right now shows as {{label:approvals.processing}}.

To go through the list, use the Up and Down Arrow keys. {{label:workspace.review}} shows each request you move to.

## {{label:approvals.selectMultiple}} {#select-multiple}

Approves several pending requests in one step. Show check boxes with **{{label:approvals.selectMultiple}}** on the toolbar, select the requests, then select **{{label:approvals.approveSelectedLabel}}**. While at least two requests you can approve are listed, **{{label:approvals.selectMultiple}}** is available.

Phoenix approves them one at a time, newest first. At the first one that doesn't succeed, it stops, and the rest stay pending and selected. A batch holds at most 50 requests, so selecting all picks the first 50. Select **{{label:approvals.cancelSelection}}** to leave without approving.

You can't select expired requests or requests that need a value you enter. Approve a request that needs a value in [{{label:workspace.review}}](guide:window.review#approve).

Use it only for requests you already know well. Each one still runs exactly as {{label:workspace.review}} shows it.

## {{label:common.loadMore}} {#load-more}

Loads the next 50 requests, or the next 10 on a phone.
