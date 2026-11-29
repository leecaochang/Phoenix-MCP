---
{ "id": "wizard.connect", "title": "連線外部應用程式", "parent": "workspace.accessKeys", "order": 106 }
---
選擇你的應用程式，取得確切的命令或設定，其中已填入此金鑰的機密值。現在就複製：Phoenix 只儲存金鑰的雜湊，無法再次顯示該值。如果遺失，請輪換金鑰以取得新值。

對於 ChatGPT、Claude 或它們的手機應用程式，請選擇 **{{label:wizard.methodOAuth}}**。這些應用程式透過 OAuth 登入。開啟 **{{label:oauth.switchLabel}}**，然後依照你的應用程式的步驟操作。你不需要複製任何機密內容。

**{{label:wizard.testConnection}}** 會等待應用程式的第一個請求。**{{label:wizard.connectLater}}** 會現在完成，把測試留到之後。

停留在此步驟時，一旦應用程式使用此金鑰登入，或智慧體傳送第一個請求，Phoenix 就會提示你。之後 **{{label:wizard.next}}** 會略過測試。

如果 OAuth 核准對話方塊列出多個金鑰，請選擇這一個。登入時段開放時間最近的金鑰會列在最前面。
