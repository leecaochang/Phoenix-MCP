---
{ "id": "window.changes", "title": "{{label:shell.tabChanges}}", "parent": "workspace.changes", "order": 1, "keywords": ["history", "list", "versions"], "sectionKeywords": { "filters": ["type", "action", "search"] }, "covers": ["frontend_src/views/ChangesView.tsx", "frontend_src/shell/changes.tsx", "frontend_src/utils/dashboard_names.ts"] }
---
This window lists every change Phoenix keeps, newest first. Select one to compare it in [{{label:workspace.comparison}}](guide:window.comparison). The list updates itself as agents make changes.

## {{label:logs.filters}} {#filters}

Shows a type filter, an action filter ({{label:changes.actionCreate}}, {{label:changes.actionEdit}}, {{label:changes.actionDelete}}, or {{label:changes.actionRollback}}), and a search box. Open them from the toolbar. The filters look through every recorded change, not only the rows on screen. Search looks at each change's item, type, action, summary, and who made it.

If you change a filter or the search, Phoenix clears your selection. To reset all three, select **{{label:logs.clearFilters}}**. Closing the filters turns them off, but your choices come back when you reopen them.

## The list {#list}

Each row shows when the change was made, the item, the action, its type, and who made it. A change by an agent shows the access key's name, and a restore from this panel shows {{label:changes.byAdmin}}.

Sort, move, and hide columns from the column header's menu. Drag a header's edge to resize a column. The count under the list includes changes not loaded yet.

## {{label:common.loadMore}} {#load-more}

Loads the next 100 changes. Load all you need before you sort by another column, because sorting covers only the changes loaded so far.
