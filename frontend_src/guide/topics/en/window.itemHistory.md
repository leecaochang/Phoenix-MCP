---
{ "id": "window.itemHistory", "title": "{{label:workspace.itemHistory}}", "parent": "workspace.changes", "order": 3, "keywords": ["versions", "timeline", "earlier"], "covers": ["frontend_src/views/ChangesView.tsx"] }
---
This window lists every change Phoenix keeps for the item of the change you chose, newest first, and marks that change. Select a change to compare it. **{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** then move through this list.

When the item has more than one change, this window opens by itself under the {{label:shell.tabChanges}} list. If you close it, it stays closed until you reopen it from **{{label:workspace.options}}**.

Phoenix keeps the 20 newest changes to each item. When an entity is renamed, its changes move to its new ID, so its history stays in one list.
