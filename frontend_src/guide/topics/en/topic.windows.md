---
{"id": "topic.windows", "title": "Working with Windows", "parent": "workspace.my", "order": 10, "keywords": ["layout", "arrange", "workspace", "window", "toolbar", "accessibility"], "sectionKeywords": {"toolbar": ["workspace buttons", "help menu", "documentation", "tools"], "toolbar-options": ["icons only", "icons and text", "text only", "single row", "single column", "dock", "float toolbar", "collapse"], "title-bar": ["fold", "maximize", "close", "float", "dock window"], "window-menu": ["move left", "move right", "move up", "move down", "pin", "unpin", "resize with keyboard", "always show icons and text"], "arranging": ["drag", "resize", "border", "scroll"], "closing": ["show window", "reopen", "hidden"], "defaults": ["my default", "reset", "reset this workspace", "reset all workspaces", "layout"], "saved": ["sync", "other computer", "browser"], "phones": ["mobile", "narrow", "tablet", "move up", "move down", "load more", "rows"], "keyboard": ["shortcuts", "context menu", "escape"], "guide": ["guide", "pop out", "pop in", "separate window", "contents", "search", "search history", "recent searches"], "screen-reader": ["screen reader", "VoiceOver", "NVDA", "JAWS", "accessibility"]}, "covers": ["frontend_src/shell/Toolbar.tsx", "frontend_src/utils/stickySelection.ts", "frontend_src/shell/ToolButton.tsx", "frontend_src/shell/Shell.tsx", "frontend_src/shell/dock/TitleBar.tsx", "frontend_src/shell/dock/controller.ts", "frontend_src/shell/storage.ts", "frontend_src/shell/PhoneStack.tsx", "frontend_src/shell/phoneLayout.ts", "frontend_src/ui/table/rowLimit.ts", "frontend_src/ui/table/ShownRows.tsx", "frontend_src/shell/dock/", "frontend_src/shell/areaFocus.ts", "frontend_src/shell/sync.ts", "frontend_src/shell/toolbarFit.ts", "frontend_src/shell/tools.ts", "frontend_src/shell/windowTools.tsx", "frontend_src/shell/Reconnecting.tsx", "frontend_src/shell/guide.tsx", "frontend_src/shell/guideTarget.ts", "frontend_src/guide/search.ts", "frontend_src/utils/connection.ts", "frontend_src/utils/list_search.ts", "frontend_src/ui/ActionButton.tsx", "frontend_src/ui/Menu.tsx", "frontend_src/ui/InlineConfirm.tsx", "frontend_src/ui/table/settings.ts", "frontend_src/ui/popup.ts", "frontend_src/components/FilterInput.tsx"]}
---
Each workspace is a set of windows you can arrange as you like. Phoenix remembers the arrangement for you, on every computer you sign in from.

## The toolbar {#toolbar}

The first row has a button for each workspace. **{{label:shell.tabApprovals}}** shows how many requests are waiting. **{{label:shell.agentChat}}** opens the chat, and **{{label:shell.help}}** shows or hides {{label:help.title}} and the Guide.

The second row holds the tools of the windows you have open, such as {{label:logs.filters}} or {{label:common.refresh}}. A tool that several windows share appears once and acts on all of them.

While a filter or search box holds text, an X shows at its right end. Select it to clear the box.

## {{label:workspace.toolbarOptions}} {#toolbar-options}

Open them from the toolbar's last button, or right-click the toolbar.

- Choose how the toolbar's buttons look: **{{label:workspace.iconsAndText}}** (default), **{{label:workspace.iconsOnly}}**, or **{{label:workspace.textOnly}}**. Buttons inside windows follow your choice too.
- **{{label:workspace.singleRow}}** puts the tools on the same row as the workspace buttons while they fit, and goes back to two rows when they don't.
- **{{label:workspace.singleColumn}}** puts a toolbar docked at a side or floating upright in one column while it fits, and in two when it doesn't. It's the same choice as {{label:workspace.singleRow}}, so it stays when the toolbar turns.
- Dock the toolbar along any edge. To float it and place it anywhere, select **{{label:workspace.floatToolbar}}** or drag its grip.
- **{{label:workspace.collapseToolbar}}** shrinks a floating toolbar to its grip, and its menu then shows only **{{label:workspace.expandToolbar}}**. A docked toolbar doesn't collapse.

## The title bar {#title-bar}

Drag a window by its title bar. The buttons beside the title fold it to its title bar, float it above the workspace, maximize it, and close it.

A floating window stays put while the workspace scrolls. **{{label:workspace.dockWindow}}** puts it back where it was. To nudge it across the workspace, use **{{label:workspace.moveLeft}}** and the other move options in its menu. To resize it, select **{{label:workspace.resizeKeyboard}}** there.

## The window menu {#window-menu}

Open it from the title bar's menu button, or right-click the title bar.

- **{{label:workspace.moveLeft}}** and the other move options take the window past its neighbor on that side, so you don't have to drag it.
- **{{label:workspace.resizeKeyboard}}**: Left and Right Arrow change the width, Up and Down the height. Press Escape when you're done.
- **{{label:workspace.pinTop}}** and **{{label:workspace.pinBottom}}** keep a window in a band that doesn't scroll. **{{label:workspace.unpin}}** returns it.
- **{{label:workspace.addToMy}}** copies it to [My Workspace](guide:workspace.my).
- **{{label:workspace.alwaysLabels}}** shows icons and text on this window's buttons, even when you choose **{{label:workspace.iconsOnly}}** or **{{label:workspace.textOnly}}** for the toolbar.

## The Guide {#guide}

All workspaces share one Guide window, and it shows the page for the window you're working in. When you select a control, it goes to the section about that control. Use **{{label:guide.back}}**, **{{label:guide.forward}}**, **{{label:guide.contents}}**, and **{{label:guide.search}}** at the top to find your way.

Selecting a control again brings the Guide back to its section, even from {{label:guide.search}} or another page.

Before you type anything, **{{label:guide.search}}** lists the last 10 searches made in this browser. Select one to search for it again.

The first time it opens, the Guide shows [Welcome to the Guide](guide:topic.welcome), a short demo of what it does. After that, it opens on the page for where you are, and **{{label:guide.back}}** still leads to Welcome. After you select **{{label:workspace.restorePanelDefaults}}**, the Guide shows Welcome first again.

Fold, maximize, or close it from its title bar. To move or resize it with the keyboard, use its menu. If you close it in one workspace, it closes in all of them. Beside the setup wizard, the Guide stays open without its fold, menu, maximize, and close buttons, but you can still drag and resize it.

**{{label:agentchat.popOut}}** moves the Guide to a browser window of its own, so it can sit beside Home Assistant. It keeps following what you select in the panel. **{{label:agentchat.popIn}}** brings it back, and closing that window closes the Guide.

It stays popped out only while the Phoenix panel is open. After a reload it's back inside the panel. **{{label:agentchat.popOut}}** isn't available on a phone, or while the Guide sits beside the setup wizard.

## Arranging windows {#arranging}

Drop a window on another window's edge to put it beside, above, or below it. Up to four windows fit side by side. Drag the border between two windows to resize them.

The {{label:shell.tabAccessKeys}} and {{label:shell.tabSettings}} workspaces scroll, and each of their windows is as tall as its content. The other workspaces fit the screen, so their windows share its height. Only {{label:workspace.myWorkspace}} can scroll instead, if you enable [{{label:workspace.verticalScrolling}}](guide:workspace.my#scrolling).

## Table columns {#columns}

Open a column header's menu to sort, move, or hide that column. You can't hide the last visible column. Show a hidden column again from any column's menu. **{{label:table.resetColumns}}** restores the default column order, widths, and sorting, and shows every hidden column.

## Closing and showing windows {#closing}

Closing a window hides it in this workspace. Show it again from **{{label:workspace.options}}**, and it returns to the place it had.

To bring back {{label:help.title}}, use the **{{label:shell.help}}** menu. For {{label:attention.title}}, select **{{label:workspace.showAttention}}**. In {{label:workspace.myWorkspace}}, closing a window removes it.

## Your arrangements {#defaults}

Right-clicking an empty part of the workspace also opens **{{label:workspace.options}}**.

- **{{label:workspace.saveMyDefault}}** keeps this workspace's arrangement, including table columns. **{{label:workspace.restoreMyDefault}}** brings it back.
- **{{label:workspace.restoreOriginal}}** puts this workspace back as Phoenix first arranged it, and resets its table columns. Your My Default stays.
- **{{label:workspace.restorePanelDefaults}}** does that for every workspace. It also resets the toolbar, {{label:help.title}}, and the Guide, and empties {{label:workspace.myWorkspace}}. Every workspace keeps its My Default.

## How arrangements are saved {#saved}

Phoenix saves your arrangement as you work, for your Home Assistant user. Another computer picks it up the next time it loads Phoenix, but phones keep an arrangement of their own. A maximized window is saved at its place in the arrangement, not maximized.

While the browser tab stays open, each window also keeps the row you selected. If you follow a link to a Home Assistant page and come back, the same finding, request, change, or record is still selected. Filters you opened stay open with their values, even when you reload the page.

## On a phone {#phones}

A phone shows each workspace's windows in one column you scroll, with the toolbar in two rows across the top. The column stays when you turn the phone sideways. A narrow browser window on a computer or tablet shows the same column.

Each title bar has buttons to fold the window, open its menu, and close it. There's no dragging on a phone. Use the window menu instead:

- **{{label:workspace.moveUp}}** and **{{label:workspace.moveDown}}** swap the window with its neighbor in the column.
- **{{label:workspace.addToMy}}** and **{{label:workspace.alwaysLabels}}** work as they do on a computer.
- **{{label:agentchat.maximize}}** fills the screen with the window, and **{{label:agentchat.restore}}** brings the column back.

**{{label:workspace.options}}**, the toolbar's last button, shows closed windows again and saves, restores, or resets your arrangement.

Long lists show 10 rows at a time. **{{label:common.loadMore}}** adds the next 10 rows to a list that scrolls instead of growing taller.

The Guide opens at the bottom of the column. {{label:help.title}} and {{label:notifications.title}} aren't available on a phone.

## Keyboard {#keyboard}

F6 moves to the next area: the toolbar, each window in the order you see them, the Guide, and {{label:shell.agentChat}}. Shift+F6 moves back. When you return to an area, you're back where you left off. Tab still moves between the controls inside it.

Every menu opens with Enter, Space, or Down Arrow. Use the arrow keys, Home, and End to move through it, and Escape to close it. The keyboard's menu key opens the menu of the control in focus.

If the control you're on goes away, focus moves to its window or to the window in its place. This happens, for example, when you close a window or decide a request. Delete and Backspace never close a window.

## Using a screen reader {#screen-reader}

The panel works with a screen reader. Windows, fields, and buttons have names in your language, including the ones that show only an icon.

Phoenix announces changes that happen away from your focus, such as a finished batch approval or a restored change.

Once you stop typing, Phoenix says how many rows match your filter or search. It announces errors straight away. An error shown as a message stays until you dismiss it. In **{{label:approvals.selectMultiple}}**, your screen reader reads the number of selected requests each time you select one.

When you press F6 to move to {{label:help.title}}, it keeps showing the text for the control you just left.

Tab stops only once on a table with selectable rows. Then use the arrow keys, Home, and End to move between rows. In the {{label:accessKeys.permissionsTree}}, the arrow keys move between the levels without changing anything. Press Enter or Space to set a level.
