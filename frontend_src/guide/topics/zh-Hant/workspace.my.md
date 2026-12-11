---
{ "id": "workspace.my", "title": "我的工作區", "order": 70, "keywords": ["收藏", "個人", "自訂佈局"], "sectionKeywords": { "adding": ["新增到我的工作區", "複製"], "removing": ["關閉", "移除"], "scrolling": ["縱向捲動", "更高"], "chat": ["agent chat", "停駐", "浮動 agent chat"], "phones": ["手機"] } }
---
{{label:workspace.myWorkspace}}會彙整您在其他工作區中最常用的視窗。它一開始是空的。要在您新增視窗之前不在工具列上顯示它的按鈕，請啟用[{{label:settings.hideEmptyMyLabel}}](guide:window.settingsGeneral#hide-empty-my)。

相關：[使用視窗](guide:topic.windows)

## 新增視窗 {#adding}

在視窗選單中選擇 **{{label:workspace.addToMy}}**。視窗仍會留在它自己的工作區，兩份副本會顯示同一筆所選記錄。篩選、欄和大小在每份副本中各自獨立。

第一個視窗會填滿工作區。之後新增的每個視窗會放在其他視窗旁邊或下方。

## 移除視窗 {#removing}

在這裡關閉視窗會將它移除。若要把它找回來，請從它自己的工作區再次新增。若要從空白工作區重新開始，請選擇 **{{label:workspace.restoreOriginal}}**。

在這裡選擇 **{{label:workspace.saveMyDefault}}** 可儲存佈局及其中的視窗。之後 **{{label:workspace.restoreMyDefault}}** 會帶回您在儲存後移除的視窗。

## {{label:workspace.verticalScrolling}} {#scrolling}

讓工作區變高並可捲動。預設為關閉。停用時，視窗會共用螢幕高度。

可在此處任一視窗的選單中啟用它。啟用後，每個視窗會恢復上次啟用捲動時的高度，沒有記錄的視窗則至少達到其預設高度。

啟用後，拖曳視窗下方的邊框即可將它調高。

## {{label:agentchat.title}} {#chat}

若要將 {{label:agentchat.title}} 停駐在這裡，請在它自己的選單中選擇 **{{label:workspace.addToMy}}**。顯示其他工作區時，{{label:agentchat.title}} 會浮在其上。回到這裡時它會再次停駐。**{{label:agentchat.floatChat}}** 會取消停駐。如果在這裡關閉它，就會徹底關閉 {{label:agentchat.title}}。

如果您在其他地方關閉了 {{label:agentchat.title}}，它會保持關閉。若要開啟它，請在這裡它的空白視窗中選擇 **{{label:shell.agentChat}}**。

## 在手機上 {#phones}

在手機上，新增和移除視窗的方法相同。手機保有自己的{{label:workspace.myWorkspace}}，且無法向其中新增 {{label:agentchat.title}}。
