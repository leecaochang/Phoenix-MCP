---
{ "id": "topic.healthVerdicts", "title": "发现的判断", "parent": "window.healthDetails", "order": 11, "keywords": ["判断", "审阅", "推翻"], "sectionKeywords": { "shown": ["需要处理", "可能正常", "无法判断", "严重程度", "理由", "共同原因"], "yours": ["推翻", "管理员判断", "标为"] } }
---
[审阅](guide:topic.healthReview#verdicts)会为它判断的每个发现给出判断。[{{label:health.detailsTitle}}](guide:window.healthDetails#judgement)会显示这个判断，您也可以在那里推翻它。

## 判断带来的变化 {#shown}

如果审阅判断该发现确有问题，顶部一行会显示“{{label:health.verdictReal}}”。如果审阅改变了严重程度，您看到的就是审阅给出的严重程度。

判断为“{{label:health.verdictExpected}}”时，它会取代严重程度。判断为“{{label:health.verdictUnsure}}”时，它会显示在严重程度旁边。如果审阅给出了理由，“{{label:health.sectionWhy}}”部分会显示它。

对于许多问题，“{{label:health.sectionWhy}}”部分还会说明它们通常由什么引起，或者为什么重要。判断为“{{label:health.verdictExpected}}”时，它会省略这部分，只显示审阅给出的理由。

如果判断为“{{label:health.verdictExpected}}”，“{{label:health.sectionTodo}}”部分会说明目前无需操作，并给出问题持续发生时应采取的步骤。

审阅也可能指出几个发现共有的原因。在[摘要](guide:window.healthSummary#review)中，该原因会作为标题，列在它所解释的那组发现上方。只有当审阅没有给该发现单独的理由时，“{{label:health.sectionWhy}}”部分才会显示这个共同原因。

审阅从不判断安全发现。

## 您的判断 {#yours}

您的判断会为所有管理员取代审阅的判断，并在该发现存在期间一直有效。只要您的判断还在，之后的审阅都会跳过这个发现。

一个发现只保留一位管理员的判断，以最后设定的人为准。
