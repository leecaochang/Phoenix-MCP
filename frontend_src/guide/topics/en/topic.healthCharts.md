---
{ "id": "topic.healthCharts", "title": "Finding Charts", "parent": "window.healthDetails", "order": 10, "keywords": ["chart", "graph", "history"], "sectionKeywords": { "battery": ["battery chart", "days left", "dashed line", "trend"], "other": ["stuck reading", "readings", "offline", "drop-outs", "states per hour", "database"] } }
---
Some findings in [{{label:health.detailsTitle}}](guide:window.healthDetails#evidence) have a chart in their {{label:health.sectionEvidence}} section.

## Battery {#battery}

A battery finding shows the battery level for the last 90 days. A dashed line extends the trend to the level set in [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds).

## Other findings {#other}

- For a stuck reading, or one outside the usual range, the chart shows the sensor's last 14 days. For one outside the range, it also marks the range's lowest and highest values for that kind of sensor.
- For a device that drops out or goes offline, the chart shows up to 14 days, one row a day. The chart marks each time the device was offline, so drop-outs at the same time each night line up.
- For drop-outs, the finding counts only those of 30 minutes or less in the 7 days before the scan, and the chart highlights them.
- For an entity that fills the database, the chart shows how many states it recorded in each hour of the last 7 days.

If the device's history is shorter, the chart starts where its history starts. If the device was already offline when its history starts, the chart can't tell when it went offline. It says the device has been offline for every day its history covers, so the time shown is a minimum.
