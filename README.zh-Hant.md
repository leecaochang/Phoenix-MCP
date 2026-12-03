# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | **繁體中文** | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP 實際運作效果](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP 與其他適用於 Home Assistant 的 MCP 伺服器不同。它不是一開始就擁有完整存取權限，而是一開始沒有任何存取權限。您為每項任務建立一個存取金鑰，該金鑰只能存取您選擇的工具和實體。對智慧體來說，它無法存取的實體看起來與不存在的實體沒有區別。

額外的安全層（[MESA](https://github.com/leecaochang/mesa-core)）可以讓實體必須經您確認才能操作，或完全禁止操作，無論存取金鑰允許什麼。智慧體永遠不需要長期存取權杖（LLAT），因為它會讓智慧體取得您帳戶的完整存取權限。

- 變更可以先預覽並核准，大多數還可以復原。
- 經過專門設計，盡量減少工具呼叫，因此複雜的查詢完成得更快。
- 管理 ESPHome、Zigbee、Matter、Z-Wave 和 Music Assistant 裝置。
- 預設記錄每一次操作，記錄以易於理解的對話形式呈現。
- 新增您的提供者的 API 金鑰，即可在 Home Assistant 內與您的家聊天，無需外部應用程式。
- 透過 OAuth 登入或存取金鑰連接您的應用程式。Phoenix 會顯示適用於 Claude Code、Codex、Cursor 等的確切設定指令。
- 決策提供者讓雲端或本機模型執行簡單的指令，從而減少對主 AI 模型的使用。
- 接入 Home Assistant 內建的語音智慧體、資料生成、影像生成、Assist 工具提供者和決策提供者功能，讓它們藉由您所選的模型獲得 Phoenix 完整的安全框架。
- 藉助您的 AI 模型對 Home Assistant 進行全面的健康檢查，Phoenix 會引導您自行或透過智慧體完成修復。

Phoenix MCP 完全在 Home Assistant 內執行，無需部署單獨的服務。它支援 26 個 API 提供者，包括 Ollama、llama.cpp 和 vLLM 等本機伺服器，面板提供 16 種語言。

引導式設定讓您在幾分鐘內從安裝到取得可用的智慧體。其背後是 184 個用於讀取、控制和編寫您的設定的工具。面板採用熟悉的視窗式介面。完整文件已內建。

## 螢幕截圖

![存取金鑰視窗和權限樹](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

在**存取金鑰**中，每個智慧體都有自己的金鑰。選擇一個**角色**，然後在**權限樹**中決定它能存取什麼，可以細化到單一實體。

![核准請求和儀表板卡片預覽](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

在**核准**中，您會在儀表板卡片新增之前看到它的預覽。這裡智慧體請求新增一張卡片，在您選擇**核准**之前不會有任何變更。

![在儀表板上方開啟的 Agent Chat](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** 在 Home Assistant 中隨處可用。這裡它建立了一張卡片，並在做出任何變更之前等待您的核准。

![健康檢查會掃描您的系統以找出問題，並協助您修復](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**健康檢查**會請您的 AI 模型（本機或雲端）審查您的安裝並提出改進建議。

## 文件

內建了互動式指南：開啟 **Phoenix MCP** 面板，從**說明**選單中選擇**指南**。它介紹每個視窗和設定、權限、功能和安全。您工作時，指南會跟隨您的選擇，並且支援完整搜尋。

<!-- ha-marketplace:exclude-start -->

## 需求

- Home Assistant 2026.7.0 或更高版本。

## 安裝

選擇此按鈕，在您的 Home Assistant 中開啟 Phoenix MCP：

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

或者自行安裝。

**Home Assistant 2026.11 或更新版本**

1. 前往 **設定 > Marketplace**，選擇 **瀏覽**，然後搜尋 `Phoenix MCP`。
2. 開啟 Phoenix MCP，選擇 **安裝**。僅在 Home Assistant 要求時才需要重新啟動。

**Home Assistant 2026.7 至 2026.10**

1. 開啟 HACS，搜尋 `Phoenix MCP`。
2. 開啟 Phoenix MCP，選擇 **下載**。
3. 重新啟動 Home Assistant。

**手動安裝**

1. 將 `custom_components/phoenix_mcp` 資料夾複製到 Home Assistant 設定目錄下的 `custom_components` 資料夾中。
2. 重新啟動 Home Assistant。
<!-- ha-marketplace:exclude-end -->

## 開始使用

安裝完成後，選擇此按鈕將 Phoenix MCP 新增到 Home Assistant：

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

或者前往**設定 > 裝置與服務 > 新增整合**，搜尋 **Phoenix MCP**。完成這個單步驟設定，然後開啟側邊欄中的 **Phoenix MCP** 面板並選擇**設定智慧體**。精靈會引導您建立存取金鑰、選擇它可以做什麼，並連接 Agent Chat 或外部應用程式。

## 問題與回饋

請在 [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues) 回報問題。

<!-- ha-marketplace:exclude-start -->
## 未來支援說明

Phoenix MCP v2.3.0 是最後一個支援 Home Assistant 2026.7 至 2026.10 的版本。下一個 Phoenix 版本將要求 Home Assistant 2026.11.0 或更新版本。

- **在 Home Assistant 2026.11 或更新版本上：** 您無需執行任何操作。
- **在 Home Assistant 2026.7 至 2026.10 上：** 您可以繼續使用 2.3.x，但要繼續取得 Phoenix MCP 的更新和安全性修正，請將 Home Assistant 更新到 2026.11 或更新版本。
<!-- ha-marketplace:exclude-end -->
