---
{ "id": "window.comparison", "title": "{{label:workspace.comparison}}", "parent": "workspace.changes", "order": 2, "keywords": ["diff", "before", "after"], "sectionKeywords": { "restore": ["undo", "rollback", "revert"], "views": ["code editor", "side by side", "stacked", "preview"] }, "covers": ["frontend_src/views/ChangesView.tsx", "frontend_src/shell/changes.tsx", "frontend_src/components/DiffView.tsx", "custom_components/phoenix_mcp/admin/changes.py", "frontend_src/components/YamlView.tsx", "frontend_src/components/DashboardPreview.tsx"] }
---
This window shows how the item looked before and after the change you chose. The window also shows the item's type, who made the change, what the change was, when it happened, and a short summary.

## Stepping through changes {#step}

**{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** move through the list you chose the change from: the {{label:shell.tabChanges}} list, or {{label:workspace.itemHistory}}.

## The views {#views}

Phoenix compares before and after line by line, with removed lines in red and added lines in green. Switch between **{{label:changes.lineViewShort}}** and **{{label:changes.codeEditorShort}}**, and between **{{label:changes.stackedShort}}** and **{{label:changes.sideBySideShort}}**.

For a dashboard change, **{{label:common.preview}}** also shows the dashboard as it looks before or after the change. Phoenix remembers your choice of view in this browser, and {{label:shell.tabApprovals}} uses it too.

## {{label:changes.restore}} {#restore}

Puts the item back as it was before this change (**{{label:changes.restoreBefore}}**) or right after it (**{{label:changes.restoreAfter}}**). A restore runs with your authority as an administrator, so it needs no approval. A guardrail set to {{label:rules.modeReadOnly}} or {{label:rules.modeHide}} can still refuse it.

If a choice isn't available, it's grayed out and the reason shows under it. For example, that side doesn't exist, the entity was deleted, or the choice is {{label:changes.restoreAfter}} on the item's newest change. An automation, script, or scene that uses YAML tags such as `!secret` is grayed out too.

If the restore no longer fits the item as it is now, Phoenix can still refuse it after you confirm.

Related: [What a restore can put back](guide:topic.configurationHistory#restore)

### Confirming {#confirm}

Selecting a side asks you to confirm in place. Select **{{label:changes.confirmRestoreButton}}**, or **{{label:changes.cancelRestore}}** to back out.

If a dashboard restore brings back templates, custom cards that run code, or pictures or links from other sites, the confirmation lists them. Your confirmation is the review, so check them first.

When you confirm, Phoenix reloads the item. If it has a newer change or the restore no longer fits, Phoenix restores nothing and tells you. The same happens if a dashboard restore would now bring back templates, custom cards, pictures, or links that the confirmation didn't list.

Before you try again, check the item as it is now.

### After a restore {#after-restore}

Phoenix records the restore as a new change, with {{label:changes.actionRollback}} as its action, and selects it. To undo it, select **{{label:changes.restoreBefore}}** on that change.
