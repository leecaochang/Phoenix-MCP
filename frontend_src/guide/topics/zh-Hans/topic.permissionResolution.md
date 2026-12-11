---
{ "id": "topic.permissionResolution", "title": "权限如何判定", "parent": "window.permissions", "order": 1, "keywords": ["优先级", "继承", "解析", "为何被拒绝访问"], "sectionKeywords": { "examples": ["示例", "完整示例", "做法"], "indirect": ["间接控制", "自动化", "脚本", "场景", "触发", "!"], "always-blocked": ["阻止", "从不", "phoenix_mcp", "内部传感器"] } }
---
无论请求来自哪个应用或功能，Phoenix 都以相同方式判定访问密钥上的每个请求。{{label:settings.healthLabel}}则使用[自己的访问](guide:topic.healthAccess)。

## 顺序 {#order}

1. 不存在的实体为 {{label:perms.stateNotFound}}。
2. Phoenix 自己的实体永远无法访问。
3. {{label:personas.home_companion.label}} 密钥只能访问其家用设备。
4. 直通密钥跳过权限树，可以读取和控制其他所有内容。如果您限制了该密钥，它只能访问向语音助手公开的实体。
5. 否则 Phoenix 读取权限树：实体、其设备、它所属的主设备（如有），然后是它的域。
6. 最后，[护栏](guide:window.guardrails)适用于每个密钥，包括直通密钥。{{label:rules.modeHide}}会阻止访问该实体，{{label:rules.modeReadOnly}}只允许读取。

## 拒绝访问优先 {#deny}

权限树中任何一级的 {{label:perms.letterRed}} 都会拒绝访问，即使实体本身设为 {{label:perms.letterGreen}}。

含有 {{label:perms.letterRed}} 成员的组也会被拒绝，因为对组的操作会触及该成员。在范围更大的请求中（例如整个区域），Phoenix 会跳过该组，只对其余实体执行操作。“更改开关的设备类型”实体算作包含其背后开关的组。场景、脚本和自动化不算作组。

## 最近的授权决定结果 {#nearest}

否则由最近的 {{label:perms.letterYellow}} 或 {{label:perms.letterGreen}} 决定。实体自身的设置最先，然后依次是其设备、其主设备和其域的设置。如果每一层都是 {{label:perms.letterGrey}}，结果为 {{label:perms.stateNoAccess}}。

## 示例 {#examples}

### 读取所有灯，控制一个房间 {#example-one-room}

把灯域设为 {{label:perms.letterYellow}}，把客厅的灯设为 {{label:perms.letterGreen}}。其他每盏灯都是 {{label:perms.stateRead}}。客厅的灯是 {{label:perms.stateWrite}}，因为它自身的设置最近。

### 控制所有灯，除了一间卧室 {#example-except}

把灯域设为 {{label:perms.letterGreen}}，把客卧的设备设为 {{label:perms.letterRed}}。其他每盏灯都是 {{label:perms.stateWrite}}，客卧的灯是 {{label:perms.stateDeny}}。

### 在您允许的设备上屏蔽一个传感器 {#example-one-sensor}

把媒体播放器的设备设为 {{label:perms.letterGreen}}，把它的信号强度传感器设为 {{label:perms.letterRed}}。智能体可以控制播放器，但看不到该传感器。

## 语音助手和{{label:settings.voiceCard}} {#household}

有人对语音助手或{{label:settings.voiceCard}}说话时，Phoenix 还会把结果限制为该 Home Assistant 用户可以看到和控制的内容。

相关：[家用扬声器可用的能力](guide:topic.tools#household)

## 已禁用的实体 {#registry-only}

在使用权限树的密钥上，已禁用或没有当前状态的实体，只有对其设备或域授权后才可见。

## 权限树显示什么 {#tree-label}

权限树在每个名称后显示按这些规则得出的结果。在 {{label:personas.home_companion.label}} 密钥上，结果还会计入该角色的限制。密钥无法访问的设备显示 {{label:perms.stateNoAccess}}，传感器上的 {{label:perms.letterGreen}} 显示 {{label:perms.stateRead}}。无论说话者是谁，结果都相同。权限树用[徽章](guide:window.permissions#guardrails)来显示护栏。

## 通过自动化、脚本和场景控制 {#indirect}

自动化、脚本或场景以 Home Assistant 身份运行，而不是智能体。因此，对其中一个的 {{label:perms.letterGreen}} 可以让智能体触发其自身密钥无法访问的操作。例如，对门锁为 {{label:perms.letterRed}} 的密钥，仍可以通过运行会开锁的自动化来开锁。为门锁设置[护栏](guide:window.guardrails#which-rule)可以阻止这种情况。

{{label:perms.letterYellow}} 对自动化、脚本和场景是安全的：智能体可以看到它们，但无法运行它们。权限树会用“!”标记这些域。

要防范智能体触发运行，请在[{{label:workspace.guardrails}}](guide:window.guardrails)中将自动化、脚本或场景设为{{label:rules.modeConfirm}}。智能体发起的每次运行都会等待您的审批。如果其步骤会作用于设为{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}的实体，Phoenix 会直接拒绝运行。

审批只覆盖智能体请求的实体及其组成员。如果智能体启动脚本、场景或自动化，护栏还会检查其步骤作用于哪些实体，审批也会覆盖这些实体。如果这些实体在您批准前发生变化，例如组中加入了新成员，智能体必须重新提出请求。

智能体在运行输入中指定的实体，[需要与目标相同的访问权限](guide:topic.tools#actions)。Phoenix 只能看到输入中直接写明的内容，所以由片段拼出实体 ID 的脚本能绕过这项检查。

Phoenix 会检查 `script.turn_on`、按名称运行的脚本和 `automation.trigger` 的输入，无论脚本是通过其 ID、区域还是设备指定的。

`homeassistant.turn_on`、`turn_off` 和 `toggle` 会把数据不经检查直接交给脚本。因此，只有在调用不带数据时，Phoenix 才会用它们运行脚本。

有些辅助元素同样以 Home Assistant 的身份运行，例如通用恒温器、通用恒湿器和模板辅助元素。权限树不会透过它们检查其驱动的对象。[护栏](guide:window.guardrails#which-rule)会检查，除非您把该辅助元素本身设为{{label:rules.modeAllow}}。

相关：[自动化和脚本](guide:topic.tools#automations)

## 始终阻止 {#always-blocked}

无论权限树说什么，包括直通模式，任何密钥都无法访问 Phoenix 自己的实体，例如它的访问密钥传感器。属性中的机密也会被移除。

相关：[智能体永远看不到什么](guide:topic.security#hidden)
