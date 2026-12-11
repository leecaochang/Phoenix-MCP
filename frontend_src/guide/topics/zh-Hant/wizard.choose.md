---
{ "id": "wizard.choose", "title": "智慧體如何連線", "parent": "workspace.accessKeys", "order": 100 }
---
Phoenix 已安裝。此精靈會設定您的第一個智慧體，並以一個您可以觀看的測試結束。

這就是指南。它會說明這裡的每一步，之後也會說明您正在處理的內容。如果它擋住您了，可以拖曳標題列或從邊緣調整大小。

- **{{label:wizard.choiceChatTitle}}** 在 Home Assistant 內的聊天視窗中執行智慧體。您需要模型提供者的 API 金鑰，或本機 Ollama 或 OpenAI 相容伺服器的位址。
- **{{label:wizard.choiceAppTitle}}** 適用於您已在使用的 MCP 應用程式，例如 Claude Code 或 IDE。它透過持有者存取金鑰或 OAuth 登入來連線。

無論哪種方式，智慧體都會取得自己的存取金鑰，接下來的步驟會決定該金鑰可以做什麼。之後可以用 **{{label:accessKeys.setUpAgent}}** 設定更多智慧體。
