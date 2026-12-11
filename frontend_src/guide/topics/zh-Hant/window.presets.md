---
{ "id": "window.presets", "title": "{{label:accessKeys.cardPresets}}", "parent": "workspace.accessKeys", "order": 7, "keywords": ["快照", "設定組合", "切換設定"] }
---
預置是此金鑰已儲存的一組設定。在預置之間切換可快速變更金鑰，例如一個謹慎的日常預置和一個範圍較廣的維護預置。在[{{label:workspace.general}}](guide:window.settingsGeneral#presets)中選擇 **{{label:settings.presetsLabel}}** 後，此視窗會出現。

預置包含金鑰的角色、能力、權限樹、直通模式、助理公開範圍、工具宣告、核准等待和速率限制。它不包含金鑰的名稱或指引。

每個金鑰最多可以有八個預置。正在使用的預置顯示 {{label:accessKeys.presetActive}}。{{label:accessKeys.presetModified}} 表示金鑰自該預置上次儲存以來已變更。

## {{label:accessKeys.presetSwitchTo}} {#switch-to}

您確認後，套用所選的預置。Phoenix 會先向您顯示會變更什麼，如果預置會啟用直通模式，您也要確認這一點。

切換前，Phoenix 會把金鑰的目前設定儲存到目前的預置。如果想捨棄這些設定，請在切換前使用 **{{label:accessKeys.presetRevertToSaved}}**。

切換會告知已連線的智慧體金鑰的設定已變更，並重設金鑰的速率限制計數。

## {{label:accessKeys.presetRevertToSaved}} {#revert}

在您確認後，捨棄自目前預置儲存以來所做的變更。在 **{{label:accessKeys.presetSwitchTo}}** 之前使用它，可以讓這些變更不進入目前的預置。

## {{label:accessKeys.presetSaveCurrent}} {#save-current}

把金鑰的目前設定儲存為新預置，並使其成為目前預置。先輸入最多 40 個字元的名稱。您原來所在的預置仍會保留上次儲存的狀態。

## 重新命名和刪除 {#rename-delete}

就地編輯預置名稱，最多 40 個字元。按 Enter 儲存或按 Esc 取消。**{{label:accessKeys.delete}}** 會在您確認後刪除預置。您不能刪除目前預置。
