---
{ "id": "window.comparison", "title": "{{label:workspace.comparison}}", "parent": "workspace.changes", "order": 2, "keywords": ["差異", "更改前", "更改後"], "sectionKeywords": { "restore": ["復原", "回滾", "還原"], "views": ["程式碼編輯器", "並排", "堆疊", "預覽"] } }
---
所選變更，即該項目在此變更前後的樣子。視窗還會顯示項目的類型、變更者、變更是什麼、發生的時間，以及簡短摘要。

## 在變更間切換 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 會在你選擇變更的清單中移動：{{label:shell.tabChanges}}清單或{{label:workspace.itemHistory}}。

## 檢視 {#views}

前後內容會逐行比較，刪除的列顯示為紅色，新增的列顯示為綠色。在 **{{label:changes.lineViewShort}}** 和 **{{label:changes.codeEditorShort}}** 之間切換，也在 **{{label:changes.stackedShort}}** 和 **{{label:changes.sideBySideShort}}** 之間切換。

儀表板變更也可以顯示為 **{{label:common.preview}}**，繪製變更前或變更後的儀表板。這些選擇會儲存在此瀏覽器中，並與{{label:shell.tabApprovals}}共用。

## {{label:changes.restore}} {#restore}

把項目恢復到此變更之前（**{{label:changes.restoreBefore}}**）或之後（**{{label:changes.restoreAfter}}**）的狀態。還原以你的管理員權限執行，因此無需核准。

無法使用的選項會顯示為灰色，原因顯示在其下方。例如，該側不存在、實體已刪除，或它是項目最新變更上的{{label:changes.restoreAfter}}。使用了 `!secret` 等 YAML 標籤的一側也會顯示為灰色。

即使確認後，如果還原不再符合目前項目，仍可能被拒絕。

相關：[還原可以放回什麼](guide:topic.configurationHistory#restore)

### 確認 {#confirm}

選擇一側會要求你就地確認。選擇 **{{label:changes.confirmRestoreButton}}**，或選擇 **{{label:changes.cancelRestore}}** 退出。

如果還原儀表板會帶回範本、會執行程式碼的自訂卡片，或來自其他網站的圖片或連結，確認框會列出它們。你的確認就是審核，所以請先檢查它們。

你確認時，Phoenix 會重新載入該項目。如果它有更新的變更，或這次還原已不再適用，Phoenix 不會還原任何內容並會告知你。如果儀表板還原此時會帶回確認框沒有列出的範本、自訂卡片、圖片或連結，結果也一樣。

重試前請先檢查該項目的目前狀態。

### 還原之後 {#after-restore}

Phoenix 會把還原記錄為一次新變更，其操作為{{label:changes.actionRollback}}，並選取它。若要復原它，請在該變更上選擇 **{{label:changes.restoreBefore}}**。
