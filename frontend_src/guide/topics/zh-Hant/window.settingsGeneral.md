---
{ "id": "window.settingsGeneral", "title": "{{label:workspace.general}}", "parent": "workspace.settings", "order": 7, "sectionKeywords": { "hide-empty-my": ["工具列", "我的工作區", "空"], "language": ["翻譯", "地區設定"], "theme": ["深色模式", "淺色模式"], "color-theme": ["色彩", "調色盤", "外觀", "Spartan", "Wayfinding", "Framed", "Mist", "Office", "Aubergine", "Autumn"], "presets": ["預置"], "inject": ["護欄按鈕", "菱形", "星形"], "about": ["版本", "發行版", "Pro"] } }
---
選擇面板的語言和主題，啟用或停用選用功能，並查看您的版本。

## {{label:settings.languageLabel}} {#language}

面板的語言。**{{label:settings.languageAuto}}** 會使用您的 Home Assistant 個人資料語言；如果 Phoenix 不支援該語言，則使用英文。每種語言都以自己的名稱列出。

此選擇僅適用於目前的瀏覽器，並會立即變更面板和 {{label:agentchat.title}}。

## {{label:settings.themeLabel}} {#theme}

在淺色和深色之間切換面板、指南和 {{label:agentchat.title}}。可選{{label:settings.themeLight}}、{{label:settings.themeDark}}或{{label:settings.themeAuto}}（預設）；{{label:settings.themeAuto}}會跟隨 Home Assistant 的深色模式。此選擇僅適用於目前的瀏覽器。

## {{label:settings.colorThemeLabel}} {#color-theme}

立即變更整個面板、指南和 {{label:agentchat.title}} 的色彩。每種配色主題都有淺色和深色版本，由 {{label:settings.themeLabel}} 決定您看到哪一個。此選擇僅適用於目前的瀏覽器。

- **{{label:settings.colorTheme.wayfinding}}**：類似 {{label:settings.colorTheme.spartan}}，但每個工作區在其工具列按鈕、工具和視窗圖示上有自己的色彩。
- **{{label:settings.colorTheme.autumn}}**：鏽褐色工具列帶襯著暖色紙面，搭配棕褐色視窗標題列和焦橙色按鈕。
- **{{label:settings.colorTheme.aubergine}}**：深梅色工具列帶搭配梅色按鈕，類似流行的團隊聊天應用程式。
- **{{label:settings.colorTheme.office}}**：藍色工具列帶和白色視窗，類似桌面辦公套件。
- **{{label:settings.colorTheme.mist}}**：整體柔和的藍色，搭配藍色按鈕和選取效果。
- **{{label:settings.colorTheme.spartan}}**（預設）：黑白配色，只在有意義的地方使用色彩。
- **{{label:settings.colorTheme.framed}}**：視窗有彩色邊框和標題列，您正在使用的視窗邊框更醒目。

狀態色彩在每個主題中都保持含義：綠色表示允許，紅色表示拒絕存取，琥珀色表示等待您。在 {{label:settings.colorTheme.mist}} 和 {{label:settings.colorTheme.office}} 中，{{label:perms.levelRead}}權限會顯示為紫色，因為藍色已經是它們的按鈕色彩。

除 {{label:settings.colorTheme.spartan}} 外的每個主題還會為三個角色著色：{{label:personas.home_companion.label}}為金色，{{label:personas.new_user.label}}為綠色，{{label:personas.custom.label}}為藍色。

## {{label:settings.presetsLabel}} {#presets}

預置會儲存存取金鑰的整套設定，讓您可以切換金鑰的設定。啟用預置會給每個金鑰一個起始預置，並在{{label:shell.tabAccessKeys}}中顯示{{label:accessKeys.cardPresets}}視窗。預設為關閉。

每個金鑰最多可以儲存 8 個預置。停用預置會隱藏它們，但不會刪除它們。

相關：[存取金鑰](guide:workspace.accessKeys)

## {{label:settings.injectLabel}} {#inject}

向 Home Assistant 自己的頁面新增護欄按鈕。包括實體、自動化、腳本、場景、輔助項目和人員清單，以及裝置、分區和整合頁面。只有管理員能看到它們。預設為關閉。

按鈕是一個四角星形，和側邊欄中的 Phoenix 圖示一樣。項目沒有自己的護欄時，它只顯示輪廓；有自己的護欄時，它以該護欄的顏色填滿。

選擇它會開啟一個列出五種護欄的小視窗。對於實體或裝置，視窗中有一行說明{{label:rules.modeInherit}}會套用什麼。

變更會在頁面下次完整載入時生效。如果按鈕在某個頁面上失敗，它們會停用直到頁面重新載入，但設定仍保持開啟。

相關：[{{label:workspace.guardrails}}](guide:window.guardrails)

## {{label:settings.hideEmptyMyLabel}} {#hide-empty-my}

在您向 **{{label:workspace.myWorkspace}}** 新增視窗之前，工具列上不顯示它的按鈕。在視窗選單中使用 **{{label:workspace.addToMy}}** 新增一個視窗，按鈕就會回來。{{label:workspace.myWorkspace}}顯示在螢幕上時，按鈕會保留。每個使用面板的人都有自己的{{label:workspace.myWorkspace}}。預設關閉。

## {{label:settings.about}} {#about}

顯示您的發行版、Phoenix 版本、面板組建版本，以及 Phoenix 支援的最舊 Home Assistant 版本。選擇發行版名稱可開啟它的存放庫。Marketplace 發行版還會連結到 Phoenix MCP Pro。

Phoenix MCP 有兩個發行版：Marketplace 發行版和 [Phoenix MCP Pro](guide:topic.pro)。Pro 增加了 Marketplace 發行版不允許的工具，例如寫入檔案和變更 YAML 設定。要安裝 Pro，請在 Marketplace 中使用 **從連結新增** 並輸入 Pro 的 GitHub 連結。[切換到 Pro](guide:topic.pro#switch)中有詳細步驟。
