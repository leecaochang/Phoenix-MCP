---
{ "id": "topic.healthCharts", "title": "发现图表", "parent": "window.healthDetails", "order": 10, "keywords": ["图表", "曲线", "历史"], "sectionKeywords": { "battery": ["电池图表", "剩余天数", "虚线", "趋势"], "other": ["读数卡住", "读数", "离线", "掉线", "每小时状态", "数据库"] } }
---
[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)中的一些发现，在“{{label:health.sectionEvidence}}”部分带有图表。

## 电池 {#battery}

电池发现会以图表显示过去 90 天的电量，并用一条虚线标出其趋势到达[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)所设电量的位置。

## 其他发现 {#other}

- 读数卡住或超出常见范围时，图表会显示传感器过去 14 天的读数。对于超出范围的读数，图表还会标出这类传感器常见范围的最低值和最高值。
- 掉线和离线设备会显示最多过去 14 天，每天一行。设备每次离线都有一个标记，因此每晚同一时间的掉线会上下对齐。
- 对于掉线，发现只统计扫描前 7 天内持续 30 分钟或更短的掉线，图表会突出显示这些掉线。
- 占满数据库的实体会以图表显示它在过去 7 天每小时记录了多少条状态。

如果设备的历史记录更短，图表会从其历史记录开始的地方开始。如果那时设备已经离线，图表无法知道它何时离线。图表会说设备在其历史记录覆盖的全部天数里都处于离线状态，它显示的离线时长是最少的可能时长。
