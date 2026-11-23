---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["evidence", "battery chart", "fix"], "sectionKeywords": { "evidence": ["location", "country", "network owner", "DB-IP", "unusual", "new country", "data centre", "VPN", "Tailscale", "Cloudflare", "Nabu Casa", "proxy", "tunnel", "forwarded headers", "release notes", "not read", "outside lookups", "OSV", "vulnerability", "backward-incompatible", "breaking update", "broken reference", "missing entity", "battery", "chart", "days left", "driven by", "automations", "tidy-up", "no area", "device class", "unused helper", "unused script", "security", "sign-in", "failed sign-in", "multi-factor", "access token", "new user", "administrator", "trusted networks", "trusted proxies", "webhook", "plain HTTP", "uptime monitor", "secrets.yaml", "password in YAML", "pass-through", "OAuth", "MESA off", "revoke key", "remove sign-in", "delete token", "turn MESA on", "make local only", "Zigbee", "mesh", "router", "link quality", "Thread", "border router"], "actions": ["ask", "ignore", "check again", "open", "map the mesh", "make preferred", "turn on and restart", "availability", "MQTT broker"], "judgement": ["verdict", "probably fine", "needs attention", "overrule", "reason"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/components/HealthChart.tsx"] }
---
One finding: what is wrong, since when, and what you can do about it.

## Evidence {#evidence}

The details depend on the problem: the devices behind a failed integration, a log excerpt, or the versions of a pending update.

With a decision account set up, Phoenix reads a pending update's release notes and ranks an update that might break something High. When the notes say nothing, as with Home Assistant Core's, the update is marked as not read. Open its release notes before installing.

With **{{label:health.sectionOutside}}** on, Phoenix reads Core's release notes itself and lists the backward-incompatible changes for integrations you use; any such change ranks the update High. A patch release of the version you run carries only bug fixes. It also lists known vulnerabilities in your custom integrations' packages, with the version that fixes them.

A broken reference lists the entities that no longer exist, similar entities that do, and, for a dashboard, the card paths. A reference inside a custom card is only possibly broken, since its fields need not be entity ids. The agent asks you before it picks a replacement that isn't clear.

A control path finding lists each automation that drives the device, what it does, through which scene, script or target, and when it runs. Fix it in the automations themselves.

A tidy-up names the one change that fixes it. A device with no area is left out of area commands, cards and voice requests; the agent sets its area from the areas its name suggests, or asks you.

A sensor with a unit but no device class gets no long-term graphs; the agent sets one of the classes its unit allows. Nothing else about the device or sensor changes.

A helper or script you made is unused when nothing in Home Assistant refers to it and Assist can't use it. It also hasn't changed or run in the idle days, as far back as history goes.

**{{label:health.removeOne}}** queues its removal for your approval. If something outside Home Assistant uses it, ignore the finding.

A radio network finding comes from the Zigbee mesh or from Thread. A router other devices depend on lists the devices that lose their path to the coordinator if it fails. A weak link shows its best link quality, from 0 to 255. Move the device, or add a mains-powered router near it.

Zigbee2MQTT keeps no map of its mesh. **{{label:health.mapMesh}}** queues one mesh scan for your approval, and the mesh slows while it runs, which can take a few minutes on a large mesh. Later scans use that map until it is a month old. ZHA keeps its own map.

When Zigbee2MQTT doesn't report offline devices, a dead plug or light keeps its last state. **{{label:health.turnOnAvailability}}** queues the change for your approval. Zigbee2MQTT then restarts, and Zigbee devices can't be reached for about a minute. A backlog of messages waiting for the MQTT broker means Home Assistant sees changes late; check the broker.

A Thread finding comes from the Thread networks Home Assistant holds credentials for and the border routers it hears on your local network. Health sends nothing to the network. Matter adds Thread devices only on the preferred network, and reaches them only through that network's border routers.

A Matter finding comes from the map the Matter server keeps, so Health sends nothing to the devices. It names Thread routers other devices depend on, devices whose every link is weak, and devices the Matter server can't reach while their entities still show values.

When there is no map, or it is a month old, **{{label:health.mapMatter}}** queues one map for your approval. It asks every Matter device for its neighbours, and the Thread mesh is busier while it runs.

With no preferred network, the agent makes one of the stored networks preferred; with one stored, **{{label:health.makePreferred}}** queues it for your approval. Fix the others in Home Assistant or in the border routers' own apps.

A mesh scan starts only with at least seven minutes of Health access left; **{{label:health.accessExtend}}** first when it is close.

A security finding comes from the Security Checkup. Sign-in covers failed sign-ins and their addresses, bans switched off, administrators without multi-factor authentication, and sign-ins from a public address that user hasn't used before.

The first checkup only learns those addresses. If you don't recognise a new place, **{{label:health.placesForgetPlace}}** keeps it unusual, so it is reported again. With **{{label:health.sectionOutside}}** on, each public address shows its country and network owner.

A new sign-in place, or a token used from outside, then ranks High when its country has no usual sign-in place and is not your home's. It also ranks High on a data centre, cloud or VPN network that none of the usual places uses. Addresses inside your network or a Tailscale network are never looked up.

When sign-ins reach Home Assistant through a proxy that does not pass on each visitor's address, such as a tunnel add-on, Phoenix cannot see where anyone signs in from. Turning on forwarded headers fixes that.

Access covers long-lived access tokens unused for 90 days or used from outside, and users and administrators added since the last checkup. It also lists integrations added in the last 30 days, and frequent restarts. These findings are explained, never judged by the AI model.

Exposure covers trusted networks, a trusted proxy range wider than a proxy needs, and webhook triggers that accept calls from the internet. It also reports an outside address on plain HTTP, and no service outside the home that notices when Home Assistant stops.

Secrets in files lists passwords, keys and tokens written straight into YAML files, and web addresses that contain a user name and password. It shows the file, the line and the key name, never the value.

Phoenix access covers Phoenix's own keys and OAuth sign-ins unused for 90 days, pass-through keys with no expiry date, and MESA switched off.

Some security findings have a repair: **{{label:health.revokeKey}}**, **{{label:health.removeSignIn}}**, **{{label:health.deleteToken}}**, **{{label:health.turnOnMesa}}** and **{{label:health.makeLocalOnly}}**. Each waits for your approval, and checks again before it runs that the key, sign-in or token is still unused. A key that Assist, voice or AI Task uses is never revoked.

A pass-through key with no expiry date has no repair, because a key's expiry is set when it is created. Create a new key with an expiry date, move the app to it, and revoke the old one.

A battery shows its level over the last 90 days and a dashed line where its trend reaches the empty level. When a battery starts draining faster, the line follows its last week.

Hover over the chart, or focus it and use the arrow keys, to read one day. A battery that reports in large steps, or charges and drains, gets no projection.

## The review {#judgement}

The [review](guide:window.healthSummary#review)'s verdict and its reason. When the review changed the severity, the rules' severity shows beside it. A cause the finding shares with others is named too.

**{{label:health.markFine}}** and **{{label:health.markReal}}** set your own verdict, for every administrator; **{{label:health.markReal}}** also puts back the rules' severity. **{{label:health.useReviewerVerdict}}** removes your verdict. Yours lasts while the finding does, and the model does not review that finding again meanwhile.

## Actions {#actions}

- **{{label:health.askAgent}}** sends the finding to the Health agent, which proposes its fix. When the finding has no fix in Phoenix, it is **{{label:health.askExplain}}** instead.
- **{{label:health.openInHa}}** opens the item in Home Assistant.
- **{{label:health.checkAgain}}** scans this finding's section again. It needs your Health access.
- **{{label:health.mapMesh}}** queues the Zigbee mesh scan for your approval, without the agent. **{{label:health.reviewApproval}}** then opens that request in Approvals.
- **{{label:health.mapMatter}}** queues the Matter map for your approval, without the agent.
- **{{label:health.removeOne}}** queues the removal of an entity its integration no longer provides. For a group of them, **{{label:health.removeAll}}** queues one approval that removes them all.
- For devices with no area, **{{label:health.setSuggestedAreas}}** queues one approval that moves each device into the one area its name suggests. Devices with no clear suggestion wait for you or the agent.
- **{{label:health.ignore}}** hides the finding for every administrator: until it changes, for 7 days, or until you show it again.

A finding about a device MESA prohibits stays out of the agent's reach. Fix it yourself.

After an approved fix runs, Phoenix checks the finding again. It shows **{{label:health.statusFixed}}** only when the problem is gone. A firmware update is watched for up to 10 minutes while the device restarts.
