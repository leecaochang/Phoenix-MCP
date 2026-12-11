---
{ "id": "window.healthIgnored", "title": "{{label:health.ignoredTitle}}", "parent": "workspace.health", "order": 4, "keywords": ["隱藏", "忽略"] }
---
您或其他管理員忽略的發現，以及每個發現保持隱藏多久。選擇 **{{label:health.unignore}}** 可將其放回清單。

您選擇 **{{label:health.ignoreUntilChanged}}** 忽略的發現，會在問題有所變化時自動回來，例如電池發現的嚴重程度升高。僅僅重新估算電池還能用多久，不算變化。

問題只是持續得更久並不算變化，除非嚴重程度升高。例如，離線裝置在一天後會從「{{label:health.severityMedium}}」升為「{{label:health.severityHigh}}」，因此它的發現會回來一次。

如果缺少的實體換成了另一個，則算變化，即使缺少實體的數量沒變。
