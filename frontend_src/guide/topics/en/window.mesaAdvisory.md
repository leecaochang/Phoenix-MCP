---
{ "id": "window.mesaAdvisory", "title": "{{label:workspace.advisory}}", "parent": "workspace.mesa", "order": 4, "keywords": ["MESA", "findings", "notices", "warnings"], "sectionKeywords": { "inspection": ["templates", "blueprint", "partially inspected"], "validation": ["trigger", "condition", "triggers automations"], "orphans": ["orphaned", "missing", "deleted target"], "dismiss": ["hide", "restore notices"], "refresh": ["stale", "update", "out of date"] }, "covers": ["frontend_src/views/MesaWindows.tsx", "frontend_src/shell/mesa.tsx", "custom_components/phoenix_mcp/mesa.py", "custom_components/phoenix_mcp/__init__.py"] }
---
This window lists things MESA noticed while checking your profiles and automations. It appears only while it has something to show, and nothing in it changes how MESA treats an action.

## Partly inspected automations {#inspection}

Some automations use templates or blueprints, so MESA couldn't read every entity they touch. Select **{{label:mesa.viewAutomationDetails}}** to list those automations. You don't need to do anything.

## Trigger findings {#validation}

A finding appears when an entity's profile sets {{label:mesa.fieldTriggersAutomations}} to {{label:mesa.trigNone}}, but an automation still uses that entity. A use in a trigger is an error, and a use in a condition is a warning. Each finding says what to change, in the profile or in the automation.

Related: [{{label:mesa.fieldTriggersAutomations}}](guide:window.mesaEditor#triggers-automations)

## Orphaned profiles {#orphans}

These profiles point to an entity, device, area, or integration that no longer exists, for example after you remove a device. An integration counts as gone when it has no entities and isn't loaded. Select a profile to open it in [{{label:workspace.profileEditor}}](guide:window.mesaEditor), where you can delete it. Phoenix never deletes them for you.

## {{label:mesa.dismiss}} {#dismiss}

Hides one group of findings in this browser. It comes back when a new finding joins the group. Select **{{label:mesa.restoreNotices}}** in the **{{label:mesa.menu}}** menu to see dismissed findings again.

## When findings update {#refresh}

MESA checks again when Home Assistant starts, when automations reload, and when you save, delete, or import a profile in Phoenix. A finding you've fixed then goes away. **{{label:mesa.rescan}}** checks again straight away.
