---
{ "id": "window.comparison", "title": "{{label:workspace.comparison}}", "parent": "workspace.changes", "order": 2, "keywords": ["差异", "更改前", "更改后"], "sectionKeywords": { "restore": ["撤销", "回滚", "还原"], "views": ["代码编辑器", "并排", "堆叠", "预览"] } }
---
所选更改，即该项目在此更改前后的样子。窗口还会显示项目的类型、更改者、更改是什么、发生的时间，以及简短摘要。

## 在更改间切换 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 会在你选择更改的列表中移动：{{label:shell.tabChanges}}列表或{{label:workspace.itemHistory}}。

## 视图 {#views}

前后内容会逐行比较，删除的行显示为红色，添加的行显示为绿色。在 **{{label:changes.lineViewShort}}** 和 **{{label:changes.codeEditorShort}}** 之间切换，也在 **{{label:changes.stackedShort}}** 和 **{{label:changes.sideBySideShort}}** 之间切换。

仪表盘更改还可以显示为 **{{label:common.preview}}**，绘制更改前或更改后的仪表盘。这些选择会保存在此浏览器中，并与{{label:shell.tabApprovals}}共享。

## {{label:changes.restore}} {#restore}

把项目恢复到此次更改之前（**{{label:changes.restoreBefore}}**）或之后（**{{label:changes.restoreAfter}}**）的状态。还原以你的管理员权限运行，因此无需审批。

不可用的选项会灰显，原因显示在其下方。例如，该侧不存在、实体已删除，或它是项目最新更改上的{{label:changes.restoreAfter}}。使用了 `!secret` 等 YAML 标签的一侧也会灰显。

即使确认后，如果还原不再适应当前项目，仍可能被拒绝。

相关：[还原可以放回什么](guide:topic.configurationHistory#restore)

### 确认 {#confirm}

选择一侧会要求你就地确认。选择 **{{label:changes.confirmRestoreButton}}**，或选择 **{{label:changes.cancelRestore}}** 退出。

如果还原仪表盘会带回模板、会运行代码的自定义卡片，或来自其他网站的图片或链接，确认框会列出它们。你的确认就是审核，所以请先检查它们。

你确认时，Phoenix 会重新加载该项目。如果它有更新的更改，或这次还原已不再适用，Phoenix 不会还原任何内容并会告知你。如果仪表盘还原此时会带回确认框没有列出的模板、自定义卡片、图片或链接，结果也一样。

重试前请先检查该项目的当前状态。

### 还原之后 {#after-restore}

Phoenix 会把还原记录为一次新更改，其操作为{{label:changes.actionRollback}}，并选中它。要撤销它，请在该更改上选择 **{{label:changes.restoreBefore}}**。
