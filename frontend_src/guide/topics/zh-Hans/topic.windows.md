---
{"id": "topic.windows", "title": "使用窗口", "parent": "workspace.my", "order": 10, "keywords": ["布局", "排列", "工作区", "窗口", "工具栏"], "sectionKeywords": {"toolbar": ["工作区按钮", "帮助菜单", "工具"], "toolbar-options": ["仅图标", "图标和文字", "仅文字", "单行", "停靠", "浮动工具栏", "收起"], "title-bar": ["折叠", "最大化", "关闭", "浮动", "停靠窗口"], "window-menu": ["左移", "右移", "上移", "下移", "固定", "取消固定", "使用键盘调整大小", "始终显示图标和文字"], "arranging": ["拖动", "调整大小", "边框", "滚动"], "closing": ["显示窗口", "重新打开", "隐藏"], "defaults": ["我的默认布局", "重置", "重置此工作区", "重置所有工作区", "布局"], "saved": ["同步", "其他电脑", "浏览器"], "phones": ["手机", "窄屏", "平板", "上移", "下移", "加载更多", "行"], "keyboard": ["快捷键", "上下文菜单", "Escape"], "guide": ["指南", "弹出", "移回", "单独窗口", "目录", "搜索", "搜索历史", "最近搜索"], "screen-reader": ["屏幕阅读器", "无障碍", "VoiceOver", "NVDA"]}}
---
每个工作区是一组您可以随意排列的窗口。Phoenix 会为您在您登录的每台电脑上记住排列方式。

## 工具栏 {#toolbar}

第一行为每个工作区提供一个按钮。**{{label:shell.tabApprovals}}** 会显示有多少请求在等待。**{{label:shell.agentChat}}** 会打开聊天，**{{label:shell.help}}** 会显示或隐藏{{label:help.title}}和指南。

第二行是您已打开窗口的工具，例如{{label:logs.filters}}或{{label:common.refresh}}。多个窗口共用的工具只显示一次，但会作用于所有窗口。

筛选框或搜索框中有文本时，框的右端会显示一个 X。选择它即可清空该框。

## {{label:workspace.toolbarOptions}} {#toolbar-options}

从工具栏的最后一个按钮打开它们，或右键点击工具栏。

- 选择工具栏按钮的显示方式：**{{label:workspace.iconsAndText}}**（默认）、**{{label:workspace.iconsOnly}}** 或 **{{label:workspace.textOnly}}**。窗口中的按钮也会采用您的选择。
- **{{label:workspace.singleRow}}** 在放得下时把工具与工作区按钮放在同一行，放不下时恢复为两行。
- **{{label:workspace.singleColumn}}** 在工具栏停靠在侧边或竖直浮动时，放得下就排成一列，放不下就排成两列。它与 {{label:workspace.singleRow}} 是同一个选项，所以工具栏转向后仍然保留。
- 把工具栏停靠到任意边缘，或用 **{{label:workspace.floatToolbar}}** 把它放到任意位置。您也可以拖动它的手柄使其浮动。
- **{{label:workspace.collapseToolbar}}** 把浮动的工具栏收缩到手柄。停靠的工具栏不会收缩。收缩后，菜单只提供 **{{label:workspace.expandToolbar}}**。

## 标题栏 {#title-bar}

拖动标题栏可移动窗口。标题旁的按钮可将其折叠到标题栏、浮动到工作区上方、最大化或关闭。

工作区滚动时，浮动窗口保持不动。**{{label:workspace.dockWindow}}** 会把它放回原处。从其菜单中，**{{label:workspace.moveLeft}}** 及其他移动项会让它在工作区中移动，**{{label:workspace.resizeKeyboard}}** 会调整它的大小。

## 窗口菜单 {#window-menu}

从标题栏的菜单按钮打开，或右键点击标题栏。

- **{{label:workspace.moveLeft}}** 和其他移动操作会把窗口移到该侧相邻窗口之外，无需拖动。
- **{{label:workspace.resizeKeyboard}}**：左右方向键更改宽度，上下方向键更改高度。完成后按 Escape。
- **{{label:workspace.pinTop}}** 和 **{{label:workspace.pinBottom}}** 会把窗口固定在不滚动的区域。**{{label:workspace.unpin}}** 会恢复它。
- **{{label:workspace.addToMy}}** 把它复制到[我的工作区](guide:workspace.my)。
- **{{label:workspace.alwaysLabels}}** 会让此窗口的按钮显示图标和文字，即使您为工具栏选择了 **{{label:workspace.iconsOnly}}** 或 **{{label:workspace.textOnly}}**。

## 指南 {#guide}

所有工作区共用一个指南窗口。它显示您正在使用的窗口对应的页面，选择一个控件会带您到介绍该控件的部分。使用顶部的 **{{label:guide.back}}**、**{{label:guide.forward}}**、**{{label:guide.contents}}** 和 **{{label:guide.search}}** 来查找。

再次选择某个控件，指南会回到该控件的部分，即使当前显示的是{{label:guide.search}}或其他页面。

搜索框为空时，**{{label:guide.search}}** 会列出在此浏览器中最近的 10 次搜索。选择一项即可再次搜索。

第一次打开时，指南会显示[欢迎使用指南](guide:topic.welcome)，这是它功能的简短演示。之后它会打开与您所在位置对应的页面，按 **{{label:guide.back}}** 仍可回到欢迎页。选择 **{{label:workspace.restorePanelDefaults}}** 后，指南会再次先显示欢迎页。

从标题栏折叠、最大化和关闭它，或从其菜单用键盘移动和调整大小。在任何地方关闭它都会在所有地方关闭。在设置向导旁边，指南保持打开，没有折叠、菜单、最大化和关闭按钮，但您仍然可以拖动和调整大小。

**{{label:agentchat.popOut}}** 会把指南移到它自己的浏览器窗口，以便放在 Home Assistant 旁边。它会继续跟随您在面板中选择的内容。**{{label:agentchat.popIn}}** 会把它移回，关闭那个窗口也会关闭指南。

它只在 Phoenix 面板打开时保持弹出。重新加载后它会回到面板内。手机上不提供此功能，它位于设置向导旁边时也不提供。

## 排列窗口 {#arranging}

把窗口放到另一个窗口的边缘，可将它放在旁边、上方或下方。最多四个窗口可以并排。拖动两个窗口之间的边框可调整它们的大小。

{{label:shell.tabAccessKeys}}和{{label:shell.tabSettings}}会滚动，每个窗口的高度与其内容一样高。其他工作区适应屏幕，因此其窗口共享屏幕高度。只有{{label:workspace.myWorkspace}}可以改为滚动，前提是您启用[{{label:workspace.verticalScrolling}}](guide:workspace.my#scrolling)。

## 表格列 {#columns}

打开列标题的菜单，可排序、移动或隐藏该列。不能隐藏最后一个可见列。可从任一列的菜单再次显示已隐藏的列。**{{label:table.resetColumns}}** 会恢复默认的列顺序、宽度和排序，并显示所有隐藏的列。

## 关闭和显示窗口 {#closing}

关闭窗口会在当前工作区隐藏它。可从 **{{label:workspace.options}}** 再次显示它，它会回到原来的位置。

{{label:help.title}}可从 **{{label:shell.help}}** 菜单重新显示，{{label:attention.title}}可从 **{{label:workspace.showAttention}}** 重新显示。在{{label:workspace.myWorkspace}}中，关闭窗口会将其移除。

## 您的排列 {#defaults}

右键点击工作区的空白处也会打开 **{{label:workspace.options}}**。

- **{{label:workspace.saveMyDefault}}** 会保留此工作区的排列，包括表格列。**{{label:workspace.restoreMyDefault}}** 会还原它。
- **{{label:workspace.restoreOriginal}}** 会把此工作区恢复为 Phoenix 最初的排列，并重置其表格列。您的“我的默认布局”会保留。
- **{{label:workspace.restorePanelDefaults}}** 会对每个工作区执行此操作，还会重置工具栏、{{label:help.title}}和指南，并清空{{label:workspace.myWorkspace}}。所有“我的默认布局”都会保留。

## 排列如何保存 {#saved}

Phoenix 会在您工作时为您的 Home Assistant 用户保存排列，另一台电脑下次加载 Phoenix 时会采用它。手机保留自己的排列。最大化的窗口会按它在排列中的位置保存，而不是保存为最大化。

只要浏览器标签页保持打开，每个窗口还会记住您选中的行。如果您点击链接前往 Home Assistant 页面后再回来，仍会选中同一个发现、请求、更改或记录。您打开的筛选会保持打开并保留其值，即使重新加载页面也是如此。

## 在手机上 {#phones}

手机把每个工作区的窗口显示为可滚动的一列，工具栏分两行位于顶部。把手机横过来时这一列保持不变。电脑或平板上的窄浏览器窗口也显示相同的一列。

每个标题栏都有折叠窗口、打开其菜单和关闭它的按钮。手机上不能拖动。请改用窗口菜单：

- **{{label:workspace.moveUp}}** 和 **{{label:workspace.moveDown}}** 会与列中相邻窗口交换位置。
- **{{label:workspace.addToMy}}** 和 **{{label:workspace.alwaysLabels}}** 的用法与电脑上相同。
- **{{label:agentchat.maximize}}** 会让窗口填满屏幕，**{{label:agentchat.restore}}** 会恢复那一列。

**{{label:workspace.options}}**，即工具栏的最后一个按钮，可再次显示已关闭的窗口，也可保存、还原或重置您的排列。

长列表一次显示 10 行。**{{label:common.loadMore}}** 会再添加 10 行，列表会在窗口内滚动，而不会变高。

指南在列的底部打开。{{label:help.title}}和{{label:notifications.title}}在手机上不可用。

## 键盘 {#keyboard}

F6 会移动到下一个区域：工具栏、按您看到的顺序排列的每个窗口、指南和{{label:shell.agentChat}}。Shift+F6 会反向移动。回到某个区域会回到您上次在该区域的位置，Tab 仍在其中的控件之间移动。

每个菜单都可以用 Enter、空格或下方向键打开。使用方向键、Home 和 End 在其中移动，按 Escape 关闭。键盘的菜单键会打开焦点所在控件的菜单。

当您所在的控件消失时，例如关闭窗口或决定请求后，焦点会移到该窗口或取代它的窗口。Delete 和 Backspace 不会关闭窗口。

## 使用屏幕阅读器 {#screen-reader}

面板可以配合屏幕阅读器使用。窗口、字段和按钮都有您所用语言的名称，只显示图标的按钮也不例外。

Phoenix 会播报焦点之外发生的变化，例如批量审批完成或某项更改已还原。

您停止输入后，Phoenix 会说出有多少行符合筛选或搜索条件。错误会立即播报。以消息形式显示的错误会一直保留，直到您将其关闭。在 **{{label:approvals.selectMultiple}}** 中，每选择一项，屏幕阅读器都会读出已选择的请求数量。

按 F6 进入{{label:help.title}}时，会保留您刚离开的控件的文本。

行可选的表格只占一个 Tab 位置。之后用方向键、Home 和 End 在行之间移动。在{{label:accessKeys.permissionsTree}}中，方向键只在级别之间移动；按 Enter 或空格才会设置，所以经过时不会改变任何内容。
