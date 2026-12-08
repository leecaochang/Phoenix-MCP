---
{ "id": "workspace.my", "title": "My Workspace", "order": 70, "keywords": ["favorites", "personal", "custom layout"], "sectionKeywords": { "adding": ["add to my workspace", "copy"], "removing": ["close", "remove"], "scrolling": ["vertical scrolling", "taller"], "chat": ["agent chat", "dock", "float agent chat"], "phones": ["mobile"] }, "covers": ["frontend_src/shell/Shell.tsx", "frontend_src/shell/workspaces.tsx", "frontend_src/shell/chatDock.tsx"] }
---
{{label:workspace.myWorkspace}} gathers the windows you use most from the other workspaces. It starts empty. To keep its button off the toolbar until you add a window, turn on [{{label:settings.hideEmptyMyLabel}}](guide:window.settingsGeneral#hide-empty-my).

Related: [Working with Windows](guide:topic.windows)

## Adding a window {#adding}

Select **{{label:workspace.addToMy}}** in a window's menu to copy it here. The original stays in its own workspace. Both copies show the same selected record, but each keeps its own filters, columns, and size.

The first window fills the workspace. Each window you add after it goes beside or under the others.

## Removing a window {#removing}

Closing a window here removes it, and you can add it again from its own workspace. To start again with an empty workspace, select **{{label:workspace.restoreOriginal}}**.

Select **{{label:workspace.saveMyDefault}}** here to keep the arrangement and its windows. **{{label:workspace.restoreMyDefault}}** then brings back windows you removed after saving.

## {{label:workspace.verticalScrolling}} {#scrolling}

Lets the workspace grow taller and scroll. Off by default. While it's off, the windows share the screen's height.

Turn it on from any window's menu here. Each window gets back its height from the last time scrolling was on, or at least its default height if it has none.

With it on, drag the border under a window to make it taller.

## {{label:agentchat.title}} {#chat}

To dock {{label:agentchat.title}} here, select **{{label:workspace.addToMy}}** in its own menu. While you're in another workspace, {{label:agentchat.title}} floats over it, and it docks again when you come back. **{{label:agentchat.floatChat}}** undocks it. If you close it here, you close {{label:agentchat.title}} altogether.

If you closed {{label:agentchat.title}} somewhere else, it stays closed. To open it, select **{{label:shell.agentChat}}** in its empty window here.

## On a phone {#phones}

On a phone, you add and remove windows the same way. A phone keeps its own {{label:workspace.myWorkspace}}, and you can't add {{label:agentchat.title}} to it.
