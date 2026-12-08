---
{ "id": "topic.passThrough", "title": "直通模式會開放什麼", "parent": "window.accessKeys", "order": 2, "keywords": ["直通模式", "不受限制", "完整存取", "限定範圍"] }
---
直通金鑰會略過{{label:accessKeys.permissionsTree}}：它可以讀取和控制所有實體，但 Phoenix 自己的實體和受[護欄](guide:workspace.guardrails)限制的實體除外。請僅對可以放心託付整個家的智慧體使用。

## 會開啟什麼 {#allows}

直通模式還會開啟以下能力。直通模式開啟期間，即使你把某項設為{{label:caps.modeDeny}}，它仍按{{label:caps.modeAllow}}計算，並且它們都不提供{{label:caps.modeConfirm}}：

- {{label:caps.cap_config_read.label}}、{{label:caps.cap_template_render.label}}、{{label:caps.cap_search.label}} 和 {{label:caps.cap_registry_read.label}}
- {{label:caps.cap_traces.label}}、{{label:caps.cap_diagnostics.label}}、{{label:caps.cap_broadcast.label}} 和 {{label:caps.cap_service_response.label}}

{{label:caps.cap_diagnostics.label}} 和 {{label:caps.cap_service_response.label}} 可能暴露系統的敏感詳細資料。

## 什麼仍由你控制 {#keeps}

其他所有能力都保留各自的設定。包括{{label:caps.cap_physical_control.label}}、{{label:caps.cap_restart.label}}、{{label:caps.cap_notify.label}}、{{label:caps.cap_camera_read.label}}、{{label:caps.cap_log_read.label}}、{{label:caps.cap_filesystem.label}}、{{label:caps.cap_esphome_yaml.label}}以及所有設定變更。設為{{label:caps.modeConfirm}}的能力仍會請求你的核准。

門鎖、警報控制面板、捲簾和閥門仍然需要 {{label:caps.cap_physical_control.label}}。Phoenix 仍會移除敏感屬性，例如攝影機串流位址。

## 縮小範圍 {#limit}

若要把直通金鑰縮小到你向 Assist 公開的實體，請在[{{label:workspace.keySettings}}](guide:window.keySettings#assist-exposure)中開啟 **{{label:accessKeys.assistExposureLabel}}**。{{label:personas.home_companion.label}} 金鑰不能使用直通模式。

## 關閉它 {#off}

在[{{label:accessKeys.permissionsTree}}](guide:window.permissions#pass-through)視窗中選擇 **{{label:accessKeys.switchToScoped}}**。金鑰會再次使用其儲存的權限樹，因此如果權限樹沒有任何授權，金鑰就無法存取任何實體。請在權限樹中授予智慧體仍需要的存取權限。
