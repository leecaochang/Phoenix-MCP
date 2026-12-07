---
{ "id": "window.notifications", "title": "{{label:notifications.title}}", "parent": "topic.windows", "order": 21, "keywords": ["messages", "history"], "sectionKeywords": { "toasts": ["toast", "popup", "dismiss", "confirmation"], "history": ["clear notification", "show notification history"] }, "covers": ["frontend_src/ui/notify.tsx", "frontend_src/shell/notifications.tsx"] }
---
This window lists the messages Phoenix showed you during this visit to the panel.

## Messages {#toasts}

After a panel action finishes, such as saving a MESA profile, a short message appears at the bottom of the screen for a few seconds. To keep it there, point at it or move to it with the keyboard. To hide it, select **{{label:notifications.dismiss}}**.

Problems usually appear in the window where they happened. A few show as a message instead, which stays until you dismiss it.

## {{label:notifications.title}} window {#history}

The window lists the last 30 messages, newest first. Each shows its time, and its date if it's from an earlier day. Phoenix keeps them until you reload the panel, and **{{label:notifications.clear}}** removes one.

The window stays closed until you select **{{label:notifications.showHistory}}** in **{{label:workspace.options}}**. On a phone, the window isn't available, but messages still appear.
