---
{ "id": "window.presets", "title": "{{label:accessKeys.cardPresets}}", "parent": "workspace.accessKeys", "order": 7, "keywords": ["快照", "設定組合", "切換設定"] }
---
預設是此金鑰已儲存的一組設定。在預設之間切換可快速變更金鑰，例如一個謹慎的日常預設和一個範圍較廣的維護預設。在[{{label:workspace.general}}](guide:window.settingsGeneral#presets)中選擇 **{{label:settings.presetsLabel}}** 後，此視窗會出現。

預設包含金鑰的角色、能力、權限樹、直通模式、Assist 公開範圍、工具宣告、核准等待和速率限制。它不包含金鑰的名稱或指引。

每個金鑰最多可以有八個預設。正在使用的預設顯示 {{label:accessKeys.presetActive}}。{{label:accessKeys.presetModified}} 表示金鑰自該預設上次儲存以來已變更。

## {{label:accessKeys.presetSwitchTo}} {#switch-to}

你確認後，套用所選的預設。Phoenix 會先向你顯示會變更什麼，如果預設會啟用直通模式，你也要確認這一點。

切換前，Phoenix 會把金鑰的目前設定儲存到目前的預設。如果想捨棄這些設定，請在切換前使用 **{{label:accessKeys.presetRevertToSaved}}**。

切換會告知已連線的智慧體其工具已變更，並重新開始金鑰的速率限制計數。

## {{label:accessKeys.presetRevertToSaved}} {#revert}

在你確認後，捨棄自目前預設儲存以來所做的變更。在 **{{label:accessKeys.presetSwitchTo}}** 之前使用它，可以讓這些變更不進入目前的預設。

## {{label:accessKeys.presetSaveCurrent}} {#save-current}

把金鑰的目前設定儲存為新預設，並使其成為目前預設。先輸入最多 40 個字元的名稱。你原來所在的預設仍會保留上次儲存的狀態。

## 重新命名和刪除 {#rename-delete}

就地編輯預設名稱，最多 40 個字元。按 Enter 儲存或按 Esc 取消。**{{label:accessKeys.delete}}** 會在你確認後刪除預設。你不能刪除目前預設。
