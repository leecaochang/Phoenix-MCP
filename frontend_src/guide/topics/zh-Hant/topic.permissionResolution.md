---
{ "id": "topic.permissionResolution", "title": "權限如何判定", "parent": "window.permissions", "order": 1, "keywords": ["優先順序", "繼承", "解析", "為何被拒絕存取"], "sectionKeywords": { "examples": ["範例", "完整範例", "做法"], "indirect": ["間接控制", "自動化", "腳本", "場景", "觸發", "!"], "always-blocked": ["阻止", "從不", "phoenix_mcp", "內部感測器"] } }
---
無論使用存取金鑰的請求來自哪個應用程式或功能，Phoenix 都以相同方式判定。{{label:settings.healthLabel}}則使用[自己的存取權限](guide:topic.healthAccess)。

## 順序 {#order}

1. 不存在的實體為 {{label:perms.stateNotFound}}。
2. Phoenix 自己的實體永遠無法存取。
3. {{label:personas.home_companion.label}} 金鑰只能存取其家用裝置。
4. 直通金鑰會略過權限樹，可以讀取和控制其他所有內容。如果您限制了該金鑰，它只能存取向助理公開的實體。
5. 否則 Phoenix 會讀取權限樹：實體、其裝置、它所屬的主裝置（如有），然後是它的域。
6. 最後，[護欄](guide:window.guardrails)適用於每個金鑰，包括直通金鑰。{{label:rules.modeHide}}會封鎖實體，{{label:rules.modeReadOnly}}只允許讀取。

## 拒絕存取優先 {#deny}

權限樹任何一級的 {{label:perms.letterRed}} 都會拒絕存取，即使實體本身設為 {{label:perms.letterGreen}}。

Phoenix 也會拒絕含有 {{label:perms.letterRed}} 成員的群組，因為對群組的操作會觸及該成員。

在範圍更大的請求中（例如整個分區），Phoenix 會略過該群組，只對其餘實體執行操作。「變更開關類別」輔助項目建立的實體，算作包含其背後開關的群組。場景、腳本和自動化不算作群組。

## 最近的授權決定結果 {#nearest}

否則，由最近的 {{label:perms.letterYellow}} 或 {{label:perms.letterGreen}} 決定。實體自身的設定最先，然後依次是其裝置、其主裝置和其域的設定。如果每一層都是 {{label:perms.letterGrey}}，結果為 {{label:perms.stateNoAccess}}。

## 範例 {#examples}

### 讀取所有燈，控制一個房間 {#example-one-room}

把燈域設為 {{label:perms.letterYellow}}，把客廳的燈設為 {{label:perms.letterGreen}}。其他每盞燈都是 {{label:perms.stateRead}}。客廳的燈是 {{label:perms.stateWrite}}，因為它自身的設定最近。

### 控制所有燈，除了一間臥室 {#example-except}

把燈域設為 {{label:perms.letterGreen}}，把客臥的裝置設為 {{label:perms.letterRed}}。其他每盞燈都是 {{label:perms.stateWrite}}，客臥的燈是 {{label:perms.stateDeny}}。

### 在您允許的裝置上封鎖一個感測器 {#example-one-sensor}

把媒體播放器的裝置設為 {{label:perms.letterGreen}}，把它的訊號強度感測器設為 {{label:perms.letterRed}}。智慧體可以控制播放器，但看不到該感測器。

## 助理和{{label:settings.voiceCard}} {#household}

有人對助理或{{label:settings.voiceCard}}說話時，Phoenix 還會把結果限制為該 Home Assistant 使用者可以看到和控制的內容。

相關：[家用揚聲器可用的能力](guide:topic.tools#household)

## 已停用的實體 {#registry-only}

在使用權限樹的金鑰上，已停用或沒有目前狀態的實體，只有在其裝置或域獲得授權時才看得到。

## 權限樹顯示什麼 {#tree-label}

權限樹在每個名稱後顯示依這些規則得出的結果。在 {{label:personas.home_companion.label}} 金鑰上，結果還包含該角色的限制。金鑰無法存取的裝置顯示 {{label:perms.stateNoAccess}}，感測器上的 {{label:perms.letterGreen}} 顯示 {{label:perms.stateRead}}。無論是誰在說話，結果都相同。護欄則在權限樹中顯示為[徽章](guide:window.permissions#guardrails)。

## 透過自動化、腳本和場景控制 {#indirect}

自動化、腳本或場景以 Home Assistant 身分執行，而不是智慧體。因此，對其中一個的 {{label:perms.letterGreen}} 可以讓智慧體觸發其自身金鑰無法存取的操作。例如，對門鎖為 {{label:perms.letterRed}} 的金鑰，仍可以透過執行會開鎖的自動化來開鎖。在該門鎖上設定[護欄](guide:window.guardrails#which-rule)可以阻止這種情況。

{{label:perms.letterYellow}} 對自動化、腳本和場景是安全的：智慧體可以看到它們，但無法執行它們。權限樹會用「!」標記這些域。

若要防範智慧體觸發執行，請在[{{label:workspace.guardrails}}](guide:window.guardrails)中將自動化、腳本或場景設為{{label:rules.modeConfirm}}。智慧體發起的每次執行都會等待您的核准。如果其步驟會操作設為{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}的實體，Phoenix 則會直接拒絕該次執行。

核准只涵蓋智慧體請求的實體及其群組成員。如果智慧體啟動腳本、場景或自動化，護欄還會檢查其步驟會操作哪些實體，核准也涵蓋這些實體。如果這些實體在您核准之前有變化（例如群組加入了新成員），智慧體必須重新提出請求。

智慧體在執行的輸入中指定的實體，[需要與目標相同的存取權限](guide:topic.tools#actions)。Phoenix 只能看到輸入中直接寫明的內容，所以由片段拼出實體 ID 的腳本能繞過這項檢查。

Phoenix 會檢查 `script.turn_on`、依名稱執行的腳本和 `automation.trigger` 的輸入，無論腳本是透過其 ID、分區還是裝置選定的。

`homeassistant.turn_on`、`turn_off` 和 `toggle` 會把資料不經檢查直接交給腳本。因此，只有呼叫不帶資料時，Phoenix 才會用它們執行腳本。

有些輔助項目同樣以 Home Assistant 的身分操作，例如通用恆溫器、通用恆濕器和模板輔助項目。權限樹不會穿過它們去檢查其驅動的對象。[護欄](guide:window.guardrails#which-rule)則會檢查，除非您在輔助項目本身設為{{label:rules.modeAllow}}。

相關：[自動化和腳本](guide:topic.tools#automations)

## 一律封鎖 {#always-blocked}

無論權限樹如何設定，即使使用直通模式，任何金鑰都無法存取 Phoenix 自己的實體，例如它的存取金鑰感測器。Phoenix 也會移除屬性中的機密。

相關：[智慧體永遠看不到什麼](guide:topic.security#hidden)
