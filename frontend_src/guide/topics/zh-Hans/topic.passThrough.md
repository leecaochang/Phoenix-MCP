---
{ "id": "topic.passThrough", "title": "直通模式会开放什么", "parent": "window.accessKeys", "order": 2, "keywords": ["直通模式", "不受限制", "完全访问", "限定范围"] }
---
直通密钥会跳过{{label:accessKeys.permissionsTree}}：它可以读取和控制所有实体，但 Phoenix 自己的实体和受[护栏](guide:workspace.guardrails)限制的实体除外。请仅对可以放心托付整个家的智能体使用。

## 会开启什么 {#allows}

直通模式还会开启以下能力。直通模式开启期间，即使你把某项设为{{label:caps.modeDeny}}，它仍按{{label:caps.modeAllow}}计算，并且它们都不提供{{label:caps.modeConfirm}}：

- {{label:caps.cap_config_read.label}}、{{label:caps.cap_template_render.label}}、{{label:caps.cap_search.label}} 和 {{label:caps.cap_registry_read.label}}
- {{label:caps.cap_traces.label}}、{{label:caps.cap_diagnostics.label}}、{{label:caps.cap_broadcast.label}} 和 {{label:caps.cap_service_response.label}}

{{label:caps.cap_diagnostics.label}} 和 {{label:caps.cap_service_response.label}} 可能暴露系统的敏感细节。

## 什么仍由你控制 {#keeps}

其他所有能力保持各自的设置。包括{{label:caps.cap_physical_control.label}}、{{label:caps.cap_restart.label}}、{{label:caps.cap_notify.label}}、{{label:caps.cap_camera_read.label}}、{{label:caps.cap_log_read.label}}、{{label:caps.cap_filesystem.label}}、{{label:caps.cap_esphome_yaml.label}}以及所有配置更改。设为{{label:caps.modeConfirm}}的能力仍会请求你的审批。

锁、警报控制面板、卷帘和阀门仍然需要 {{label:caps.cap_physical_control.label}}。Phoenix 仍会移除敏感属性，例如摄像头流地址。

## 收窄范围 {#limit}

要把直通密钥收窄到你向 Assist 公开的实体，请在[{{label:workspace.keySettings}}](guide:window.keySettings#assist-exposure)中开启 **{{label:accessKeys.assistExposureLabel}}**。{{label:personas.home_companion.label}} 密钥不能使用直通模式。

## 关闭它 {#off}

在[{{label:accessKeys.permissionsTree}}](guide:window.permissions#pass-through)窗口中选择 **{{label:accessKeys.switchToScoped}}**。密钥会再次使用其保存的权限树，因此如果权限树没有任何授权，密钥将无法访问任何实体。请在权限树中授予智能体仍需要的访问权限。
