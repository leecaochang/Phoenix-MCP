---
{ "id": "topic.healthVerdicts", "title": "發現的判斷", "parent": "window.healthDetails", "order": 11, "keywords": ["判斷", "審閱", "推翻"], "sectionKeywords": { "shown": ["需要處理", "可能正常", "無法判斷", "嚴重程度", "理由", "共同原因"], "yours": ["推翻", "管理員判斷", "標為"] } }
---
[審閱](guide:topic.healthReview#verdicts)會為它判斷的每個發現給出判斷。[{{label:health.detailsTitle}}](guide:window.healthDetails#judgement)會顯示這個判斷，你也可以在那裡推翻它。

## 判斷帶來的變化 {#shown}

如果審閱判斷該發現確有問題，頂部一列會顯示「{{label:health.verdictReal}}」。如果審閱改變了嚴重程度，你看到的就是審閱給出的嚴重程度。

判斷為「{{label:health.verdictExpected}}」時，它會取代嚴重程度。判斷為「{{label:health.verdictUnsure}}」時，它會顯示在嚴重程度旁邊。如果審閱提供了理由，「{{label:health.sectionWhy}}」部分會顯示它。

對於許多問題，「{{label:health.sectionWhy}}」部分還會說明它們通常由什麼引起，或者為什麼重要。判斷為「{{label:health.verdictExpected}}」時，它會省略這部分，只顯示審閱給出的理由。

如果判斷為「{{label:health.verdictExpected}}」，「{{label:health.sectionTodo}}」部分會說明目前無需操作，並給出問題持續發生時應採取的步驟。

審閱也可能指出幾個發現共有的原因。在[摘要](guide:window.healthSummary#review)中，該原因會作為標題，列在它所解釋的那組發現上方。只有當審閱沒有給該發現單獨的理由時，「{{label:health.sectionWhy}}」部分才會顯示這個共同原因。

審閱從不判斷安全發現。

## 你的判斷 {#yours}

你的判斷會為所有管理員取代審閱的判斷，並在該發現存在期間一直有效。只要你的判斷還在，之後的審閱都會略過這個發現。

一個發現只保留一位管理員的判斷，以最後設定的人為準。
