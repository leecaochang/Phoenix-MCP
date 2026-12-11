---
{ "id": "workspace.my", "title": "我的工作区", "order": 70, "keywords": ["收藏", "个人", "自定义布局"], "sectionKeywords": { "adding": ["添加到我的工作区", "复制"], "removing": ["关闭", "移除"], "scrolling": ["纵向滚动", "更高"], "chat": ["Agent Chat", "停靠", "浮动 agent chat"], "phones": ["手机"] } }
---
{{label:workspace.myWorkspace}}汇集了您在其他工作区中最常用的窗口。它一开始是空的。要在您添加窗口之前不在工具栏上显示它的按钮，请启用[{{label:settings.hideEmptyMyLabel}}](guide:window.settingsGeneral#hide-empty-my)。

相关：[使用窗口](guide:topic.windows)

## 添加窗口 {#adding}

在窗口菜单中选择 **{{label:workspace.addToMy}}**。窗口仍留在它自己的工作区，两份副本显示同一个已选记录。筛选、列和大小在各副本中相互独立。

第一个窗口会填满工作区。之后添加的每个窗口会放在其他窗口旁边或下方。

## 移除窗口 {#removing}

在这里关闭窗口会将其移除。要把它找回来，请从它自己的工作区再次添加。要从空工作区重新开始，请选择 **{{label:workspace.restoreOriginal}}**。

在这里选择 **{{label:workspace.saveMyDefault}}** 可保存布局及其中的窗口。之后 **{{label:workspace.restoreMyDefault}}** 会带回您在保存后移除的窗口。

## {{label:workspace.verticalScrolling}} {#scrolling}

让工作区变高并可滚动。默认关闭。禁用时，窗口共用屏幕高度。

可在此处任一窗口的菜单中启用它。启用后，每个窗口会恢复到上次启用滚动时的高度，没有记录的窗口则至少达到其默认高度。

启用后，拖动窗口下方的边框可把它调高。

## {{label:agentchat.title}} {#chat}

要将 {{label:agentchat.title}} 停靠在这里，请在它自己的菜单中选择 **{{label:workspace.addToMy}}**。显示其他工作区时，{{label:agentchat.title}} 会浮在其上。回到这里时它会再次停靠。**{{label:agentchat.floatChat}}** 会取消停靠。如果在这里关闭它，就会彻底关闭 {{label:agentchat.title}}。

如果您在其他地方关闭了 {{label:agentchat.title}}，它会保持关闭。要打开它，请在这里它的空窗口中选择 **{{label:shell.agentChat}}**。

## 在手机上 {#phones}

在手机上，添加和移除窗口的方法相同。手机保留自己的{{label:workspace.myWorkspace}}，且无法向其中添加 {{label:agentchat.title}}。
