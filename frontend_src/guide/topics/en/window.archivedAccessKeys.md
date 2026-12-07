---
{ "id": "window.archivedAccessKeys", "title": "{{label:accessKeys.archivedTitle}}", "parent": "window.accessKeys", "order": 1, "keywords": ["revoked", "expired", "old keys"], "covers": ["frontend_src/views/AccessKeyList.tsx", "frontend_src/components/ArchivedAccessKeyTable.tsx"] }
---
This window lists keys you revoked and keys that expired. **{{label:accessKeys.showArchived}}** on the toolbar opens this window over the workspace. To close it again, select a key in the {{label:shell.tabAccessKeys}} list.

An archived key keeps its name, dates, and who created it. Its capabilities, permissions, and settings are gone, and it can never be used again.

## {{label:accessKeys.deletePermanently}} {#delete-permanently}

Removes a key from this list for good. Select **{{label:accessKeys.deletePermanently}}** on the key's row, then **{{label:accessKeys.confirmDelete}}**. To cancel, select anywhere else.
