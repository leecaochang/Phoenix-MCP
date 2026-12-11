---
{ "id": "topic.healthRadio", "title": "無線網路檢查", "parent": "workspace.health", "order": 11, "keywords": ["無線電", "無線", "網狀網路"], "sectionKeywords": { "zigbee": ["網狀網路", "路由器", "連結品質", "繪製網狀網路地圖", "Zigbee2MQTT", "ZHA", "可用性", "離線回報", "MQTT 代理伺服器", "單向弱連結", "遺失的路由器", "協調器檢查"], "zwave": ["Z-Wave", "Z-Wave JS", "失效裝置", "ping", "中繼", "路由", "重建路由", "重新探訪", "移除失效裝置", "控制器", "USB 延長線", "干擾"], "thread-and-matter": ["邊界路由器", "首選網路", "設為首選", "Matter 網路圖", "繪製 Matter 網路圖", "憑證"] } }
---
掃描的{{label:health.sectionRadio}}類別會檢查您的 Zigbee、Thread、Matter 和 Z-Wave 網路。

## Zigbee {#zigbee}

對於其他裝置依賴的路由器，該發現會列出這個路由器故障時失去通往協調器路徑的裝置。對於弱連結，它會顯示該裝置最好的連結品質，範圍是 0 到 255。可以移動裝置，或在它附近加一個市電供電的路由器。

連結也可能一個方向好、另一個方向差。例如，裝置能清楚收到主要鄰近裝置的訊號，對方卻很難收到它的訊號，或者反過來。這時該發現會顯示兩個方向各自的連結品質。可以移動裝置，或在兩者之間加一個路由器。

ZHA 通常會保存自己的網狀網路地圖，但 Zigbee2MQTT 不會。使用 Zigbee2MQTT 時，在您繪製網狀網路地圖之前，Phoenix 無法找出弱連結或其他裝置依賴的路由器。每張地圖 Phoenix 會一直使用到它超過 30 天。

如果 Phoenix 回報網狀網路尚未繪製地圖，請選擇 **{{label:health.mapMesh}}** 並核准該請求。繪製期間網狀網路會變慢，在大型網狀網路上會持續幾分鐘。

只有在您核准時健康存取至少還剩七分鐘，才會開始繪製。時間不夠時，請先選擇 **{{label:health.accessExtend}}**。

如果 Zigbee2MQTT 不回報離線裝置，Home Assistant 會讓失效的插座或燈一直顯示最後的狀態。要啟用離線回報，請選擇 **{{label:health.turnOnAvailability}}**，並在 Zigbee 裝置斷線一分鐘無妨時核准該請求。核准後 Zigbee2MQTT 會重新啟動，而且健康存取至少需要還剩五分鐘。

如果訊息積壓在等待 MQTT 代理伺服器處理，Home Assistant 會延遲看到變化。請檢查該代理伺服器。

使用 Zigbee2MQTT 時，每次掃描還會詢問協調器已失去追蹤哪些路由器。這樣的路由器在 Home Assistant 中可能看起來正常，實際上卻不轉送任何內容。請在 Zigbee2MQTT 中重新設定它，或重新配對。有些轉接器無法回答，對於這些轉接器，這項檢查會在 {{label:health.coverage}} 下計為{{label:health.coverageNotCheckedLabel}}。

## Thread 和 Matter {#thread-and-matter}

Thread 發現來自 Home Assistant 保存了憑證的 Thread 網路，以及它在區域網路上找到的邊界路由器。Phoenix 讀取這些資訊時，不會向網路傳送任何內容。Matter 只在首選網路上新增 Thread 裝置，也只透過該網路的邊界路由器連線它們。

如果沒有首選網路，而 Home Assistant 只保存了一個網路的憑證，請選擇 **{{label:health.makePreferred}}** 並核准該請求。新的 Thread 裝置會加入首選網路，已在其他 Thread 網路上的裝置則留在原處。

有多個網路時，智慧體會詢問您要把哪一個設為首選。其他 Thread 發現請在 Home Assistant 或邊界路由器自己的應用程式中處理。

Phoenix 根據 Matter 伺服器保存的網路圖產生 Matter 發現，不會聯絡裝置。這些發現會列出其他裝置依賴的 Thread 路由器、只有弱連結的裝置，以及 Matter 伺服器無法連線、但實體仍顯示數值的裝置。

如果沒有網路圖，或網路圖已超過 30 天，Phoenix 會回報 Matter 網路尚未繪製。要繪製它，請在健康存取至少還剩七分鐘時選擇 **{{label:health.mapMatter}}** 並核准該請求。繪製時會詢問每個 Matter 裝置的鄰近裝置，因此執行期間 Thread 網狀網路會更繁忙。

## Z-Wave {#zwave}

Phoenix 根據 Z-Wave JS 在日常通訊中記錄的資訊產生 Z-Wave 發現，不聯絡裝置。這些資訊包括每個裝置的狀態、訊號強度、遺失的訊息，以及它最近訊息所走的路由。

失效裝置是 Z-Wave JS 無法連線的裝置。請檢查它的電源，然後在 Home Assistant 的裝置頁面上 ping 它。如果 Z-Wave JS 已有 14 天沒有收到某個失效裝置的訊息，該發現會顯示 **{{label:health.removeFailed}}**。只有在您準備好重新配對該裝置時，才選擇該按鈕並核准該請求。

如果多個裝置透過同一個裝置傳遞訊息，該發現會列出該裝置失效時會失去路由的裝置。請在它附近再新增一個市電供電的 Z-Wave 裝置。如果多個裝置因為它們所經過的裝置失效而失效，Phoenix 會在該裝置上用一個發現回報它們。

對於訊號弱或不斷失敗的連結，請選擇 **{{label:health.rebuildRoutes}}** 並核准該請求。

對於探訪沒有完成的裝置，請選擇 **{{label:health.reinterviewZwave}}** 並核准該請求。對於電池裝置，探訪會在它下次喚醒時開始。

核准 **{{label:health.removeFailed}}**、**{{label:health.rebuildRoutes}}** 和 **{{label:health.reinterviewZwave}}** 時，健康存取都至少需要還剩四分鐘。如果時間不夠，請先選擇 **{{label:health.accessExtend}}**。

經常遺失訊息的控制器，往往受到 USB 3 連接埠的干擾，無論是它插著的連接埠還是旁邊的連接埠。請把控制器插在一條短的 USB 延長線上，讓它遠離電腦。
