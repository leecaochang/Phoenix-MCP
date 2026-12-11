---
{ "id": "topic.agentChatStorage", "title": "Where {{label:agentchat.title}} Keeps Conversations", "parent": "workspace.my", "order": 11, "keywords": ["privacy", "stored", "browser", "local storage", "tabs", "sent to the provider", "history"], "sectionKeywords": { "deleted": ["30 days", "delete", "core data", "sign in", "non-administrator"], "hidden-page": ["hidden", "background", "Suspend background connections", "5 minutes", "cut off", "pop out"], "keep-connected": ["Pro", "crash", "3 minutes", "long reply"] } }
---
Each browser keeps one conversation per Home Assistant user. It survives a reload, and your tabs share it. With each message, Phoenix sends the provider the newest messages within [{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory), along with tool results. Phoenix keeps no copy on the server, except in the {{label:conversations.title}} when that's on.

If two tabs run a reply at the same time, Phoenix keeps the one that finishes last. While another tab is running a reply, this tab says so above the message box.

Related: [{{label:agentchat.title}}](guide:window.agentChat#privacy), [What leaves your home](guide:topic.security#leaves-home)

## When Phoenix deletes it {#deleted}

Phoenix deletes a conversation after 30 days without use, and when you delete core data in this browser. Other browsers keep theirs.

While {{label:settings.agentcliGlobalLabel}} or {{label:settings.injectLabel}} is on, Phoenix also deletes it when someone who isn't an administrator signs in on this browser. With both off, Phoenix doesn't load for that person, so the conversation stays.

## Hidden pages {#hidden-page}

Home Assistant closes the connection of a page left hidden for 5 minutes. This cuts off a running reply. For long replies, keep the page in view, or turn off **Suspend background connections** in your Home Assistant profile. When {{label:agentchat.title}} is popped out, the main page behind it counts too.

### Keeping a reply connected {{pro}} {#keep-connected}

Phoenix MCP Pro turns off Suspend background connections while a reply runs, so a page you hide during the reply stays connected. When the reply ends, Phoenix turns the option on again. If the page crashes, the option stays off until Phoenix loads again in this browser, and for at least 3 minutes.

A reply can still be cut off if the main page was already hidden when you sent the message.
