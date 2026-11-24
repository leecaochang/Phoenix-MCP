---
{ "id": "topic.healthRadio", "title": "无线网络检查", "parent": "workspace.health", "order": 11, "keywords": ["无线", "无线网络", "网状网络"], "sectionKeywords": { "zigbee": ["网状网络", "路由器", "链路质量", "绘制网状网络地图", "Zigbee2MQTT", "ZHA", "可用性", "离线报告", "MQTT 代理"], "thread-and-matter": ["边界路由器", "首选网络", "设为首选", "Matter 网络图", "绘制 Matter 网络图", "凭据"] } }
---
扫描中的“{{label:health.sectionRadio}}”部分会检查你的 Zigbee、Thread 和 Matter 网络。

## Zigbee {#zigbee}

对于其他设备依赖的路由器，发现会列出该路由器故障时失去通往协调器路径的设备。对于弱链路，它会显示设备最好的链路质量，范围是 0 到 255。可以移动设备，或在它附近加一个市电供电的路由器。

ZHA 通常会保存自己的网状网络地图，但 Zigbee2MQTT 不会。使用 Zigbee2MQTT 时，在你绘制网状网络地图之前，Phoenix 无法找出其他设备依赖的路由器或弱链路。Phoenix 会一直使用每张地图，直到它超过 30 天。

如果 Phoenix 报告网状网络尚未绘制地图，请选择 **{{label:health.mapMesh}}** 并批准请求。绘制期间网状网络会变慢，在大型网状网络上会持续几分钟。

只有在你批准时健康检查访问至少还剩七分钟，绘制才会开始。如果时间不够，请先选择 **{{label:health.accessExtend}}**。

如果 Zigbee2MQTT 不报告离线设备，Home Assistant 会让失效的插座或灯一直显示最后的状态。要开启离线报告，请选择 **{{label:health.turnOnAvailability}}**，并在一分钟没有 Zigbee 设备也无妨时批准请求。批准后 Zigbee2MQTT 会重启，并且需要健康检查访问至少还剩五分钟。

如果消息积压等待 MQTT 代理，Home Assistant 看到的变化就会延迟。请检查 MQTT 代理。

## Thread 和 Matter {#thread-and-matter}

Thread 发现来自 Home Assistant 保存了凭据的 Thread 网络，以及它在本地网络上找到的边界路由器。Phoenix 读取这些信息时不会向网络发送任何内容。Matter 只在首选网络上添加 Thread 设备，也只通过该网络的边界路由器连接它们。

如果没有首选网络，且 Home Assistant 只保存了一个网络的凭据，请选择 **{{label:health.makePreferred}}** 并批准请求。新的 Thread 设备会加入首选网络，已在其他 Thread 网络上的设备仍留在原网络。

有多个网络时，智能体会询问你要把哪一个设为首选。其他 Thread 发现请在 Home Assistant 或边界路由器自己的应用中修复。

Phoenix 根据 Matter 服务器保存的网络图生成 Matter 发现，不联系设备。这些发现会指出其他设备依赖的 Thread 路由器、只有弱链路的设备，以及 Matter 服务器无法连接但实体仍显示数值的设备。

如果没有网络图，或网络图已超过 30 天，Phoenix 会报告 Matter 网络尚未绘制网络图。要绘制，请选择 **{{label:health.mapMatter}}**，并在健康检查访问至少还剩五分钟时批准请求。绘制时会询问每个 Matter 设备的相邻设备，因此运行期间 Thread 网状网络会更繁忙。
