---
{ "id": "window.healthIgnored", "title": "{{label:health.ignoredTitle}}", "parent": "workspace.health", "order": 4, "keywords": ["隱藏", "忽略"] }
---
你或其他管理員隱藏的發現，以及每個發現保持隱藏多久。選擇 **{{label:health.unignore}}** 可將其放回清單。

你選擇 **{{label:health.ignoreUntilChanged}}** 忽略的發現，會在問題有所變化時自動回來，例如電池電量進一步下降。

計算小時數或天數的發現（例如裝置已離線多久）會隨時間變化。如果你以 **{{label:health.ignoreUntilChanged}}** 忽略它，即使其他方面都沒有變化，它也會在之後的掃描中回來。若要讓它保持隱藏，請改為選擇 **{{label:health.ignoreSevenDays}}** 或 **{{label:health.ignoreAlways}}**。
