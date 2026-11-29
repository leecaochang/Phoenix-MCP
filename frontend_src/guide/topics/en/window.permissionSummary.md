---
{ "id": "window.permissionSummary", "title": "{{label:accessKeys.permissionSummary}}", "parent": "workspace.accessKeys", "order": 5, "keywords": ["overview", "rules", "grants"], "covers": ["frontend_src/components/PermissionSummary.tsx", "frontend_src/views/AccessKeyDetail.tsx"] }
---
This window lists every rule set in this key's [{{label:accessKeys.permissionsTree}}](guide:window.permissions): each domain, device, or entity set to {{label:perms.letterYellow}}, {{label:perms.letterGreen}}, or {{label:perms.letterRed}}. It doesn't list rows left at {{label:perms.letterGrey}}, even if they inherit a rule.

## The table {#summary-table}

Each row shows a rule's type, name, ID, and state. When a {{label:perms.letterRed}} on the device or domain overrides the rule, the state reads {{label:perms.levelDeny}}. Sort, move, or hide columns from the column header's menu. To resize a column, drag its header's edge.

Select a row to show it in the {{label:accessKeys.permissionsTree}}. The **MESA** button on an entity row opens its MESA profile. If an entity has no profile, the button shows **+** instead and starts a new profile.

## An empty summary {#empty}

An empty summary means nothing is granted in the tree. If the key's capabilities allow them, tools that don't use the tree still work, such as those that read configuration or manage automations.

On a pass-through key, the summary says the key skips the tree instead.
