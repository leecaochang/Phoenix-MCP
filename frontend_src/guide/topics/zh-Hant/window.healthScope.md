---
{ "id": "window.healthScope", "title": "{{label:health.scopeTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["範圍", "略過", "排除", "關閉", "分區", "分類", "整合"] }
---
選擇檢查要查看的內容。清單顯示您的分區、分類、整合、裝置和實體，預設全部為 **{{label:health.scopeIncluded}}**。在某個項目上選擇 **{{label:health.scopeExcluded}}**，每次掃描都會略過它。

排除一個項目後，每次掃描也會略過其中包含的所有內容。如果您之後把裝置加入已排除的分區，或為裝置加上已排除的分類，掃描也會略過它。排除一個集線器也會略過透過它連接的裝置。

因此被一併排除的項目也會顯示 **{{label:health.scopeExcluded}}**，並註明是哪個項目排除了它。您無法單獨變更它。要重新掃描它，請重新包含排除它的那個項目。

沒有實體的裝置不會列出。如果掃描回報了您想保留的這類裝置，請在它的發現上選擇 **{{label:health.ignore}}**。

## {{label:selectBy.menu}} {#filter}

將長清單縮小為您要檢查或變更的項目。選擇 **{{label:health.scopeExcluded}}** 可查看掃描略過的所有內容。

要只查看一種項目，請在 **{{label:selectBy.menu}}** 中選擇該類型，例如 **{{label:health.excludeLabels}}**。然後在旁邊的清單中選擇一個分類，清單會顯示該分類以及帶有它的裝置和實體。分區、整合和裝置也是如此。對於實體，請選擇一個域，例如 `light`。
