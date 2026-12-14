---
{ "id": "topic.healthAccess", "title": "健康存取如何運作", "parent": "workspace.health", "order": 7, "keywords": ["授權", "同意", "健康存取", "健康檢查智慧體"], "sectionKeywords": { "reach": ["讀取", "修復", "核准", "目前掃描", "安全檢查", "使用者", "權杖", "YAML"], "limits": ["2 分鐘", "較慢的修復", "重新啟動", "管理員", "取消修復", "其他管理員"], "kill-switch": ["緊急停止開關", "停止掃描"] } }
---
健康檢查智慧體需要健康存取才能讀取家中資訊並提出修復方案。它持續一小時，除非您延長它，並且只對同意它的管理員有效。

相關：[健康存取](guide:window.healthSummary#access)

## 智慧體能接觸什麼 {#reach}

智慧體只能修復目前掃描的發現，而且只能使用每個發現自己的修復方式，每項修復都等待您的核准。

安全檢查會讀取使用者、登入工作階段、權杖和 Phoenix 本身的金鑰。若不想讓掃描接觸這些內容，請在 [{{label:settings.healthLabel}}](guide:window.settingsHealth#security) 中停用安全檢查。「{{label:health.sectionTidy}}」類別仍會讀取您的 YAML 檔案，以找出沒有任何地方使用的輔助項目和腳本。

智慧體也可以讀取您的 YAML 檔案（`secrets.yaml` 除外），以解釋 YAML 發現項或為其提出修復。Phoenix 會遮蓋名稱表明是密碼或金鑰的值。

## 何時結束 {#limits}

修復至少需要剩餘 2 分鐘的健康存取，較慢的修復需要更多時間。如果您在剩餘時間更少時核准修復，Phoenix 會取消它而不執行。

其他管理員各自開始自己的健康存取。Home Assistant 重新啟動不會結束您的存取，但如果您不再是管理員，它會提前結束。存取結束時，Phoenix 會取消它仍在等待核准的修復。

## 緊急停止開關開啟時 {#kill-switch}

[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)開啟時，您無法掃描、重新開啟或延長健康存取、使用 **{{label:health.toolAsk}}**、重新檢查發現、翻譯審閱，或將修復排入核准佇列。開啟該開關會停止正在執行的掃描，並結束所有健康存取。
