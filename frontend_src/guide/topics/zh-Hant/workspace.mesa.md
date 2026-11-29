---
{ "id": "workspace.mesa", "title": "MESA 工作區", "order": 40, "keywords": ["MESA", "安全", "策略", "控制模式"] }
---
MESA 是 Phoenix 的裝置安全層。策略會告訴 MESA 如何對待實體、裝置、分區、整合或域。例如，它決定智慧體可以自由操作、要先詢問你，還是絕不能碰。MESA 會在每個存取金鑰允許的範圍之上生效。

- [{{label:workspace.mesaProfiles}}](guide:window.mesaProfiles)：所有策略。選擇一個即可開啟，或選擇 **{{label:mesa.addProfile}}** 建立新策略。可在 **{{label:mesa.menu}}** 選單中匯入和匯出策略。
- [{{label:workspace.profileEditor}}](guide:window.mesaEditor)：所選策略。修改後儲存。
- [{{label:mesa.suggestTitle}}](guide:window.mesaSuggestions)：可能需要策略的裝置和自動化。在你儲存策略之前，不會有任何變更。
- [{{label:workspace.advisory}}](guide:window.mesaAdvisory)：MESA 的發現。此視窗僅在有發現要顯示時出現。

MESA 執行的嚴格程度由[設定](guide:window.settingsSafety#mesa-mode)中的 **{{label:settings.mesaModeLabel}}** 決定。在預設的 {{label:settings.mesaModeAdvisory}} 模式下，大多數規則只會警告智慧體。

相關：[MESA 如何決定](guide:topic.mesaRules)、[Home Assistant 頁面上的策略按鈕](guide:window.settingsGeneral#inject)
