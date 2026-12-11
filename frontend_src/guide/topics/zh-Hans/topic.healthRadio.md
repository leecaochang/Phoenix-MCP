---
{ "id": "topic.healthRadio", "title": "无线网络检查", "parent": "workspace.health", "order": 11, "keywords": ["无线", "无线网络", "网状网络"], "sectionKeywords": { "zigbee": ["网状网络", "路由器", "链路质量", "绘制网状网络地图", "Zigbee2MQTT", "ZHA", "可用性", "离线报告", "MQTT 代理服务器", "单向弱链路", "丢失的路由器", "协调器检查"], "zwave": ["Z-Wave", "Z-Wave JS", "断线设备", "ping", "中继", "路由", "重建路由", "重新问询", "移除断线设备", "控制器", "USB 延长线", "干扰"], "thread-and-matter": ["边界路由器", "首选网络", "设为首选", "Matter 网络图", "绘制 Matter 网络图", "凭据"] } }
---
扫描中的“{{label:health.sectionRadio}}”类别会检查您的 Zigbee、Thread、Matter 和 Z-Wave 网络。

## Zigbee {#zigbee}

对于其他设备依赖的路由器，发现会列出该路由器故障时失去通往协调器路径的设备。对于弱链路，它会显示设备最好的链路质量，范围是 0 到 255。可以移动设备，或在它附近加一个市电供电的路由器。

链路也可能一个方向好、另一个方向差。例如，设备能清楚收到其主要邻居设备的信号，邻居设备却很难收到它的信号，或者反过来。这时发现会显示两个方向各自的链路质量。可以移动设备，或在两者之间加一个路由器。

ZHA 通常会保存自己的网状网络地图，但 Zigbee2MQTT 不会。使用 Zigbee2MQTT 时，在您绘制网状网络地图之前，Phoenix 无法找出弱链路或其他设备依赖的路由器。Phoenix 会一直使用每张地图，直到它超过 30 天。

如果 Phoenix 报告网状网络尚未绘制地图，请选择 **{{label:health.mapMesh}}** 并批准请求。绘制期间网状网络会变慢，在大型网状网络上会持续几分钟。

只有在您批准时健康访问至少还剩七分钟，绘制才会开始。如果时间不够，请先选择 **{{label:health.accessExtend}}**。

如果 Zigbee2MQTT 不报告离线设备，Home Assistant 会让断线的插座或灯一直显示最后的状态。要启用离线报告，请选择 **{{label:health.turnOnAvailability}}**，并在一分钟没有 Zigbee 设备也无妨时批准请求。批准后 Zigbee2MQTT 会重启，并且需要健康访问至少还剩五分钟。

如果消息积压等待 MQTT 代理服务器，Home Assistant 看到的变化就会延迟。请检查 MQTT 代理服务器。

使用 Zigbee2MQTT 时，每次扫描还会询问协调器已失去跟踪哪些路由器。这样的路由器在 Home Assistant 中可能看起来正常，实际上却不转发任何内容。请在 Zigbee2MQTT 中重新配置它，或重新配对。有些适配器无法回答，对于这些适配器，这项检查会在 {{label:health.coverage}} 下计为{{label:health.coverageNotCheckedLabel}}。

## Thread 和 Matter {#thread-and-matter}

Thread 发现来自 Home Assistant 保存了凭据的 Thread 网络，以及它在本地网络上找到的边界路由器。Phoenix 读取这些信息时不会向网络发送任何内容。Matter 只在首选网络上添加 Thread 设备，也只通过该网络的边界路由器连接它们。

如果没有首选网络，且 Home Assistant 只保存了一个网络的凭据，请选择 **{{label:health.makePreferred}}** 并批准请求。新的 Thread 设备会加入首选网络，已在其他 Thread 网络上的设备仍留在原网络。

有多个网络时，智能体会询问您要把哪一个设为首选。其他 Thread 发现请在 Home Assistant 或边界路由器自己的应用中修复。

Phoenix 根据 Matter 服务器保存的网络图生成 Matter 发现，不联系设备。这些发现会指出其他设备依赖的 Thread 路由器、只有弱链路的设备，以及 Matter 服务器无法连接但实体仍显示数值的设备。

如果没有网络图，或网络图已超过 30 天，Phoenix 会报告 Matter 网络尚未绘制网络图。要绘制，请选择 **{{label:health.mapMatter}}**，并在健康访问至少还剩七分钟时批准请求。绘制时会询问每个 Matter 设备的邻居设备，因此运行期间 Thread 网状网络会更繁忙。

## Z-Wave {#zwave}

Phoenix 根据 Z-Wave JS 在日常通信中记录的信息生成 Z-Wave 发现，不联系设备。这些信息包括每个设备的状态、信号强度、丢失的消息，以及它最近消息所走的路由。

断线设备是 Z-Wave JS 无法连接的设备。请检查它的电源，然后在 Home Assistant 的设备页面上 ping 它。

如果 Z-Wave JS 已有 14 天没有收到某个断线设备的消息，发现会显示 **{{label:health.removeFailed}}**。只有在您准备好重新配对该设备时，才选择该按钮并批准请求。

如果多个设备通过同一个设备传递消息，发现会列出该设备断线时会失去路由的设备。请在它附近再添加一个市电供电的 Z-Wave 设备。如果多个设备因为它们所经过的设备断线而断线，Phoenix 会在该设备上用一个发现报告它们。

对于信号弱或不断失败的链路，请选择 **{{label:health.rebuildRoutes}}** 并批准请求。

对于问询没有完成的设备，请选择 **{{label:health.reinterviewZwave}}** 并批准请求。对于电池设备，问询会在它下次唤醒时开始。

批准 **{{label:health.removeFailed}}**、**{{label:health.rebuildRoutes}}** 和 **{{label:health.reinterviewZwave}}** 时，健康访问都至少需要还剩四分钟。如果时间不够，请先选择 **{{label:health.accessExtend}}**。

经常丢失消息的控制器，往往受到 USB 3 端口的干扰，无论是它插着的端口还是旁边的端口。请把控制器插在一根短的 USB 延长线上，让它远离电脑。
