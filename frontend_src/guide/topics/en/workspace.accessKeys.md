---
{ "id": "workspace.accessKeys", "title": "Access Keys Workspace", "order": 10, "keywords": ["agent", "token", "client", "security"] }
---
Every agent connects to Phoenix with its own access key. The key decides what the agent can do: which tools it can use, and which devices and entities it can reach.

- [{{label:shell.tabAccessKeys}}](guide:window.accessKeys): your keys. Select one to show the other windows in this workspace.
- [{{label:accessKeys.cardPersona}}](guide:window.persona) and [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities): which tools the key can use, and which wait for your approval.
- [{{label:accessKeys.permissionsTree}}](guide:window.permissions): which devices and entities the key can read or control.
- [{{label:accessKeys.permissionSummary}}](guide:window.permissionSummary): the rules set in the tree, in one table.
- [{{label:workspace.keySettings}}](guide:window.keySettings): guidance for agents, which tools they see, how long requests wait for approval, rate limits, and OAuth sign-in.
- [{{label:accessKeys.cardPresets}}](guide:window.presets): saved setups to switch between, when presets are on.
- [{{label:accessKeys.archivedTitle}}](guide:window.archivedAccessKeys): revoked and expired keys.

If you're new to Phoenix, select **{{label:accessKeys.setUpAgent}}** on the toolbar. It walks you through your first key and a test.

Related: [Setting up an agent](guide:wizard.choose), [How a permission is decided](guide:topic.permissionResolution)
