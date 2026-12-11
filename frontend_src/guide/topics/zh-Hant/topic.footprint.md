---
{ "id": "topic.footprint", "title": "Phoenix 安裝和連線的內容", "parent": "topic.security", "order": 10, "keywords": ["清單", "足跡", "相依性", "供應鏈", "對外連線", "防火牆"], "sectionKeywords": { "code": ["PyPI", "Python 套件", "Babel", "maxminddb", "MaxMind", "相依套件"], "contacts": ["網際網路", "對外連線", "主機", "遙測", "使用情況報告", "OSV", "DB-IP"], "health-reads": ["登入", "永久有效存取權杖", "機密", "YAML"], "shared-process": ["遭入侵的套件", "惡意套件", "信任"] } }
---
Phoenix 需要兩個 Python 套件，而且只連線到少數幾個地方。請查看這些套件。如果您限制對外流量，請在防火牆中允許這些地方。

相關：[哪些資料會離開您的家](guide:topic.security#leaves-home)、[什麼儲存在哪裡](guide:topic.security#stored)

## 您安裝的程式碼 {#code}

您從 Phoenix 的 GitHub 存放庫安裝它，可以透過 [Marketplace](guide:topic.install#marketplace)。

Phoenix 使用 PyPI 上的以下 Python 套件：

- Babel：Phoenix 回報狀態時，用它以您的語言寫出數字。在 [Phoenix MCP Pro](guide:topic.pro) 中，它還用來找出健康檢查的修復要設定的國家和貨幣。
- maxminddb：MaxMind 的開放原始碼位置資料庫讀取器，用來查出登入所用 IP 位址的國家和網路。只有[安全檢查](guide:topic.healthSecurity)查詢位址時，Phoenix 才會載入它。

Home Assistant OS 和 Home Assistant Container 已為 Home Assistant 自己的整合內含 Babel。只要這個副本夠新，Phoenix 就使用它。否則，或在其他安裝方式上，Home Assistant 會為 Phoenix 安裝它。

Home Assistant 只為 Phoenix 安裝 maxminddb，而且正好是 Phoenix 要求的版本。maxminddb 的新版本只會隨 Phoenix 的更新來到您這裡。

「{{label:settings.agentcliGlobalLabel}}」（用於 {{label:shell.agentChat}}）或「{{label:settings.injectLabel}}」啟用時，Home Assistant 會在每個頁面上為每位登入的人載入一個 Phoenix 指令碼。對於不是管理員的人，這個指令碼不顯示任何內容，並會刪除該瀏覽器中留下的 {{label:shell.agentChat}} 對話。

Phoenix 本身從不下載程式碼。當您核准更新來自 Marketplace 的整合，或在 [Phoenix MCP Pro](guide:topic.pro) 中核准重新安裝時，由 Marketplace 下載該整合。Phoenix 下載的檔案只包含資料，例如安全檢查的位置資料。Phoenix 只讀取這些資料，從不執行它們。

## Phoenix 連線到哪裡 {#contacts}

Phoenix 沒有自己的伺服器，不傳送使用情況報告，也不檢查更新。Home Assistant 會透過 Marketplace 告訴您有新版本。

執行時，Phoenix 只連線到以下地方：

- 您新增的每個帳戶的 AI 提供者，使用該提供者的位址。
- ESPHome 整合所用的 ESPHome Device Builder，它在您的網路中。
- 應用程式透過 OAuth 登入時為自己指定的網址。管理員開啟登入請求後，Phoenix 會從那裡讀取應用程式的名稱。Phoenix 只連線到公開位址，從不連線到您網路內部的位址。

{{label:settings.healthLabel}}中的{{label:health.sectionOutside}}預設關閉。啟用後，Phoenix 還會連線到以下地方：

- `www.home-assistant.io`，用於 Home Assistant 的版本資訊。
- `raw.githubusercontent.com`，用於 HACS 已移除存放庫清單。
- `api.osv.dev`，用於已知漏洞。Phoenix 會把自訂整合所用 Python 套件的名稱和版本傳送給它。
- `download.db-ip.com`，用於位置資料，在安全檢查掃描或{{label:health.placesTitle}}清單有位址需要查詢時連線。Phoenix 每月最多下載一次這些資料。下載失敗時，Phoenix 會在隔天重試。

即使{{label:health.sectionOutside}}已停用，每次{{label:settings.healthLabel}}掃描也會讀取待處理更新的版本資訊（Home Assistant Core 除外）。決策提供者已判斷過的版本不再讀取。版本資訊由 Home Assistant 的更新實體提供，有些會先下載，例如 Marketplace 從 GitHub 下載。

安裝或更新 Phoenix 還需要連線到 GitHub，安裝它的套件還需要連線到 PyPI。

相關：[健康檢查的部分](guide:window.settingsHealth#sections)

## 安全檢查讀取什麼 {#health-reads}

安全檢查讀取的內容比任何智慧體都多：Home Assistant 的使用者、登入記錄、永久有效存取權杖的記錄，以及 YAML 檔案。它會向管理員顯示寫有機密的每一行。智慧體只知道機密所在的位置，從不知道機密的值。

只有管理員能看到這些發現，您建立的任何存取金鑰都無法讀取它們。健康檢查智慧體在雲端 AI 模型上執行時，Phoenix 會對模型隱藏 IP 位址，以及人員、存取金鑰、權杖和自動化的名稱。檔案名稱和應用程式名稱仍然可見。

相關：[{{label:health.securityEnableLabel}}](guide:window.settingsHealth#security)、[管理員這一側](guide:topic.security#admin)

## 整合共用同一個程序 {#shared-process}

每個整合和每個 Python 套件都在 Home Assistant 自己的程序中執行，Phoenix 及其兩個套件也不例外。它們中的任何一個都能讀取 Home Assistant 能讀取的內容，包括權杖和 secrets.yaml。

- 只安裝您信任的整合，而且只安裝您需要的整合。
- 若要對照已知漏洞檢查自訂整合所用的套件，請在{{label:settings.healthLabel}}中啟用 **{{label:health.sectionOutside}}**。如果您希望保持關閉，可以不時啟用它執行一次掃描。
