---
{ "id": "topic.mesaCoverage", "title": "What MESA Covers and Keeps", "parent": "topic.mesaRules", "order": 10, "keywords": ["MESA", "coverage", "rename", "import"], "sectionKeywords": { "coverage": ["reads", "camera", "automations", "pass-through"], "not-in-editor": ["declared limits", "temporal constraints", "time window", "access roles", "import only", "calendar"], "renames": ["rename", "entity ID", "orphan", "move", "area"], "storage": ["corrupt", "damaged", "restore", "503"] } }
---
MESA checks device actions and some changes to your setup, from every source. A profile follows its entity when you rename it, and some profile fields arrive only by import.

Related: [How MESA Decides](guide:topic.mesaRules)

## What MESA covers {#coverage}

MESA applies the same way to every source: MCP clients, Agent Chat, the Voice Agent, Assist, {{label:settings.aiTaskCard}}, and {{label:settings.aiImageCard}}. It applies to pass-through access keys too.

It checks:

- Device actions, whichever command the agent uses.
- Renaming, enabling, disabling, and removing entities and devices, and moving them out of a profiled area or into one that would loosen them.
- Integration and helper changes, areas, and floors.
- Calendar and to-do changes, and notifications.
- Zigbee device changes, raw Z-Wave and ISY commands, `update.install`, ESPHome firmware installs, and ESPHome device actions. These must pass on every entity of the device and its child devices.
- An install from an ESPHome file whose device Phoenix can't work out. Once any ESPHome device is set up, MESA warns about it in {{label:settings.mesaModeAdvisory}} and refuses it in {{label:settings.mesaModeEnforced}}.

Phoenix can't work out the device of a file that takes its name from a package or a substitution. The same goes for a new file that the Device Builder doesn't list.

It doesn't check:

- Changes to automations, scripts, blueprints, scenes, dashboards, dashboard resources, labels, categories, or the Energy setup
- Backups, restarts, YAML reloads, and log levels
- ESPHome builds, and opening a Zigbee network to new devices

MESA checks reads of pictures from camera and image entities, but not state reads. Automations and scripts run inside Home Assistant, so MESA doesn't check their actions again. To control when an agent starts one, give the automation or script its own profile.

## Renaming and moving {#renames}

When you rename an entity in Home Assistant, its profile follows it straight away. If Phoenix wasn't running at that moment, the profile follows the next time Phoenix starts or reloads.

If the new ID already has a profile, Phoenix keeps both. The new ID takes the stricter control mode, enforcement, and privacy of the two, plus the limits and time windows of both. The other profile shows as an orphan for you to review. An agent's rename works the same way, after MESA checks the rename itself.

Moving something out of an area with a profile counts as a change that MESA checks, because the move could lift a rule. Moving something into one counts as a change only when the area's profile would loosen its control mode. For example, moving a switch into an {{label:mesa.modeAutonomous}} area counts.

A move also counts when the area's profile would stop a {{label:mesa.modeEnforced}} rule from being enforced. MESA checks the move against the control mode the entity has before it moves.

## If MESA can't read its profiles {#storage}

If the saved profiles are damaged, MESA doesn't start with an empty list. Phoenix refuses every change MESA would check, and [{{label:attention.title}}](guide:window.attention#problems) tells you.

The Home Assistant log says what to do: put the named copy back, or delete it to start with no profiles. Then reload Phoenix.

If Phoenix can't save a profile change, it undoes the change and shows an error, so the saved rules stay in force. A rename is the exception. The profile stays with the renamed entity, and {{label:attention.title}} tells you until a save works.

## What {{label:workspace.profileEditor}} can't set {#not-in-editor}

A profile can also hold fields that arrive only in an imported archive:

- Declared limits, such as a maximum temperature
- Time windows when stricter rules apply
- Privacy denials for certain personas
- The entity override

A limit also covers the same request sent another way. For example, `homeassistant.turn_on` counts as the entity's own `turn_on`, and every way of setting a light's brightness counts against a brightness limit.

A limit on a fan's percentage covers `fan.turn_on`, `fan.set_percentage`, and speed steps. A limit on a thermostat's `temperature` also covers `target_temp_high` and `target_temp_low`, and a limit on either covers `temperature`.

A light turned on with no brightness counts at the brightness of its default light profile. Without such a profile, a limit can't see the level the light restores.

Phoenix works out a brightness or speed step from the current level. If it can't read that level, for example because the device is unavailable, any limit on that setting refuses the step.

A limit doesn't apply to a different action with a similar effect. A command that sends no value, such as a plain turn on, passes unless the limit says to refuse it.

A time window can follow a calendar. It applies while the calendar is on, or while it's off if the window sets `negate`, and also when Phoenix can't read the calendar.

Saving a profile in {{label:workspace.profileEditor}} replaces the whole profile with what the form shows, so it removes these fields.

Related: [{{label:mesa.importTitle}}](guide:window.mesaProfiles#import)
