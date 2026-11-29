---
{ "id": "workspace.mesa", "title": "MESA 工作区", "order": 40, "keywords": ["MESA", "安全", "策略", "控制模式"] }
---
MESA 是 Phoenix 的设备安全层。策略告诉 MESA 如何对待实体、设备、区域、集成或域。例如，它决定智能体可以自由操作、要先询问你，还是绝不能碰。MESA 在每个访问密钥允许的范围之上生效。

- [{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles)：所有策略。选择一个即可打开，或选择 **{{label:mesa.addProfile}}** 新建策略。可在 **{{label:mesa.menu}}** 菜单中导入和导出策略。
- [{{label:workspace.profileEditor}}](guide:window.mesaEditor)：所选策略。修改后保存。
- [{{label:mesa.suggestTitle}}](guide:window.mesaSuggestions)：可能需要策略的设备和自动化。在你保存策略之前，什么都不会改变。
- [{{label:workspace.advisory}}](guide:window.mesaAdvisory)：MESA 的发现。此窗口仅在有发现要展示时出现。

MESA 执行的严格程度由 [设置](guide:window.settingsSafety#mesa-mode)中的 **{{label:settings.mesaModeLabel}}** 决定。默认的 {{label:settings.mesaModeAdvisory}} 模式下，大多数规则只会向智能体发出警告。

相关：[MESA 如何决定](guide:topic.mesaRules)、[Home Assistant 页面上的策略按钮](guide:window.settingsGeneral#inject)
