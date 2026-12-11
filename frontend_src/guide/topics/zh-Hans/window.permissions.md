---
{ "id": "window.permissions", "title": "{{label:accessKeys.permissionsTree}}", "parent": "workspace.accessKeys", "order": 4, "keywords": ["实体", "设备", "域", "授权", "范围"], "sectionKeywords": { "states": ["读取", "写入", "拒绝访问", "N R W D"], "select-by": ["区域", "标签", "集成", "房间"], "hints": ["实体提示", "备注"], "clear-all": ["重置权限"], "pass-through": ["限定范围模式"], "guardrails": ["徽章", "确认", "只读", "隐藏"] } }
---
决定密钥可以访问哪些设备和实体，以及它只能读取还是也可以控制。除非创建时就设为直通密钥，否则新密钥在您在权限树中授予内容之前无法访问任何东西。

## 设置访问权限 {#states}

每行有四个按钮：

- **{{label:perms.letterGrey}}**：没有自己的设置。该行沿用上一级。
- **{{label:perms.letterYellow}}**：只读。
- **{{label:perms.letterGreen}}**：读取并控制。
- **{{label:perms.letterRed}}**：拒绝访问。它会覆盖其上和其下的所有授权。

每次更改都会立即保存。再次选择当前按钮可回到 {{label:perms.letterGrey}}。在多行上拖动可一次设置多项。

使用键盘时，每行的四个按钮只占一个 Tab 位置。用方向键在 {{label:perms.letterGrey}}、{{label:perms.letterYellow}}、{{label:perms.letterGreen}} 和 {{label:perms.letterRed}} 之间移动，然后按 Enter 或空格设置当前所在的按钮。仅移动不会更改任何内容。

每个名称后的文字显示结果：{{label:perms.stateWrite}}、{{label:perms.stateRead}}、{{label:perms.stateDeny}}、{{label:perms.stateNoAccess}}或{{label:perms.stateNotFound}}。

无论您如何设置，{{label:personas.home_companion.label}} 密钥都只能访问家用设备。二元传感器、天气、日历、太阳，以及温度、湿度、光照、功率、能源和电池传感器即使设为 {{label:perms.letterGreen}} 也显示{{label:perms.stateRead}}。其他传感器和其他类型的设备显示{{label:perms.stateNoAccess}}。参见[{{label:personas.home_companion.label}}](guide:window.persona#home-companion)。

相关：[权限如何判定](guide:topic.permissionResolution)

## 权限树 {#tree}

域位于顶部，其设备和实体在下方。没有设备的实体归在 **{{label:perms.deviceless}}** 下，由部件组成的设备会把它们嵌套显示在下面。

对域或设备的授权也会覆盖之后添加给它的实体。{{label:perms.dynamicBadge}}徽章标记这类授权。“!”标记的是 {{label:perms.letterGreen}} 的影响范围比看起来更大的域，例如 homeassistant、backup、automation、script 和 scene。

标记为“{{label:perms.missingBadge}}”的行，是对不在 Home Assistant 已启用实体列表中的实体的授权。权限树末尾的“{{label:perms.unmatchedDevicesTitle}}”列出对没有已启用实体的设备（例如已移除的设备）的授权；把它们设为 {{label:perms.letterGrey}} 即可移除。

实体、设备、区域或标签发生变化时，权限树会自行更新。

## 查找内容 {#search}

在筛选框中输入，可按名称或 ID 查找域、设备或实体。匹配会忽略大小写和重音符号，也会忽略空格、点、下划线和连字符。

## {{label:selectBy.menu}} {#select-by}

把权限树缩小到一个区域、标签或集成。它只改变您看到的内容；绝不会授予任何权限。选择 **{{label:selectBy.reset}}** 可再次显示所有内容。

## 实体提示 {#hints}

提示会告诉智能体某个实体的情况，例如它是哪盏灯。**{{label:perms.addHint}}** 会出现在设为 {{label:perms.letterYellow}}、{{label:perms.letterGreen}} 或 {{label:perms.letterRed}} 的实体上。对于已有提示的实体，按钮为 **{{label:perms.editHint}}**，即使设为 {{label:perms.letterGrey}} 也是如此。

选择提示是仅用于此密钥还是用于所有密钥，输入最多 200 个字符，然后选择 **{{label:common.save}}**。保存空文本会移除提示。密钥自己的提示优先于适用于所有密钥的提示。

提示只是建议，绝不授予访问权限。智能体及其模型提供商会收到它们，因此绝不要在提示中填写机密。把实体设回 {{label:perms.letterGrey}} 会保留其提示，因此仍能访问该实体的智能体会继续收到它。

## 护栏 {#guardrails}

域、设备或实体名称后面的小徽章显示适用于它的护栏，可能是它自己的，也可能是继承的。处于{{label:rules.modeAllow}}的行不显示徽章。护栏适用于每个密钥，无论此树允许什么。

相关：[{{label:workspace.guardrails}}](guide:window.guardrails)

## {{label:workspace.clearAllPermissions}} {#clear-all}

在您确认后，工具栏上的 **{{label:workspace.clearAllPermissions}}** 会移除此密钥的所有授权，使密钥失去对所有实体的访问权限。它还会删除此密钥自己的提示；适用于所有密钥的提示会保留。此操作无法撤销。

## 直通密钥 {#pass-through}

直通密钥不使用权限树。**{{label:accessKeys.switchToScoped}}** 会立即为它重新启用权限树。

相关：[直通模式会开放什么](guide:topic.passThrough)
