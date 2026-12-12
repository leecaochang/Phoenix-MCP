---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["範圍", "略過", "排除", "關閉", "分區", "分類", "整合"] }
---
選擇檢查要查看的內容。這裡列出的每個分區、分類、整合、裝置和實體都有一個開關，預設全部啟用。開關關閉期間，每次掃描都會略過該項目。

沒有實體的裝置不會列出。如果掃描回報了您想保留的這類裝置，請在它的發現上選擇 **{{label:health.ignore}}**。

用下拉選單選擇清單顯示的內容。選擇一種類型，例如 **{{label:health.excludeAreas}}** 或 **{{label:health.excludeDevices}}**，只查看該類型。選擇 **{{label:health.excludeAll}}** 會把所有類型一起列出，一次搜尋就能找到任何項目。**{{label:health.scopeEnabled}}** 只顯示已啟用的項目，**{{label:health.scopeDisabled}}** 只顯示已停用的項目及其數量。

停用一個項目後，每次掃描也會略過其中包含的所有內容。如果您之後把裝置加入已停用的分區，或為裝置加上已停用的分類，掃描也會略過它。停用一個集線器也會略過透過它連接的裝置。

要依 ID 略過實體，請在 **{{label:health.excludePatterns}}** 下輸入一個模式（例如 `sensor.docker_*`），然後選擇 **{{label:health.addPattern}}**。`*` 符合任意文字，`?` 符合一個字元。模式必須符合整個實體 ID。