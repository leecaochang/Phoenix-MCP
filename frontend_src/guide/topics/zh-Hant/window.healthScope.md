---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["範圍", "略過", "排除", "關閉", "區域", "標籤", "整合"] }
---
選擇檢查要查看的內容。每個區域、標籤、整合、裝置和實體在這裡都有一個開關，預設全部開啟。開關開啟時，每次掃描都會查看該項目；關閉開關後，掃描會略過它。

用下拉選單選擇清單顯示的內容。選擇一種類型，例如 **{{label:health.excludeAreas}}** 或 **{{label:health.excludeDevices}}**，只查看該類型。選擇 **{{label:health.excludeAll}}** 會把所有類型一起列出，一次搜尋就能找到任何項目。

**{{label:health.scopeEnabled}}** 只顯示已開啟的項目，**{{label:health.scopeDisabled}}** 只顯示已關閉的項目及其數量。

關閉一個項目後，每次掃描也會略過掃描時其中包含的所有內容。如果你之後把裝置加入已關閉的區域，或為裝置加上已關閉的標籤，掃描也會略過它。
