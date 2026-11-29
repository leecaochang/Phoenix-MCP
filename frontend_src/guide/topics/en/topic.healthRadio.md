---
{ "id": "topic.healthRadio", "title": "Radio Network Checks", "parent": "workspace.health", "order": 11, "keywords": ["radio", "wireless", "mesh"], "sectionKeywords": { "zigbee": ["mesh", "router", "link quality", "map the mesh", "Zigbee2MQTT", "ZHA", "availability", "offline reporting", "MQTT broker", "lopsided link", "lost router", "coordinator check"], "thread-and-matter": ["border router", "preferred network", "make preferred", "Matter map", "map the Matter network", "credentials"], "zwave": ["Z-Wave", "Z-Wave JS", "dead device", "ping", "repeater", "route", "rebuild routes", "re-interview", "remove failed device", "controller", "USB extension cable", "interference"] } }
---
The {{label:health.sectionRadio}} category of a scan checks your Zigbee, Thread, Matter, and Z-Wave networks.

## Zigbee {#zigbee}

For a router other devices depend on, the finding lists the devices that lose their path to the coordinator if that router fails. For a weak link, it shows the device's best link quality, from 0 to 255. Move the device, or add a mains-powered router near it.

A link can also be good one way and poor the other. When a device hears its main neighbor well but the neighbor hears it poorly, or the reverse, the finding shows the link quality each way. Move the device, or add a router between them.

ZHA usually keeps its own map of the mesh, but Zigbee2MQTT doesn't. With Zigbee2MQTT, Phoenix can't find routers other devices depend on or weak links until you map the mesh. Phoenix uses each map until it's more than 30 days old.

If Phoenix reports that the mesh isn't mapped, select **{{label:health.mapMesh}}** and approve the request. Mapping slows the mesh while it runs, for a few minutes on a large mesh.

Mapping needs at least seven minutes of Health access left when you approve it. If time is short, select **{{label:health.accessExtend}}** first.

If Zigbee2MQTT doesn't report offline devices, Home Assistant keeps showing a dead plug or light in its last state. To turn on offline reporting, select **{{label:health.turnOnAvailability}}** and approve the request. The repair restarts Zigbee2MQTT, so approve it when you can do without Zigbee devices for a minute. It also needs at least five minutes of Health access left.

If messages pile up waiting for the MQTT broker, Home Assistant sees changes late. Check the broker.

With Zigbee2MQTT, each scan also asks the coordinator which routers it has lost track of. Such a router can look fine in Home Assistant while it routes nothing. Reconfigure it in Zigbee2MQTT, or pair it again. If an adapter can't answer, {{label:health.coverage}} counts the check as {{label:health.coverageNotCheckedLabel}}.

## Thread and Matter {#thread-and-matter}

A Thread finding comes from the Thread networks Home Assistant has credentials for and the border routers it finds on your local network. Phoenix reads these without sending anything to the network. Matter adds Thread devices only on the preferred network, and reaches them only through that network's border routers.

If there's no preferred network and Home Assistant has credentials for only one, select **{{label:health.makePreferred}}** and approve the request. New Thread devices join the preferred network, and devices already on another Thread network stay there.

With more than one network, the agent asks you which one to make preferred. Fix the other Thread findings in Home Assistant or in the border routers' own apps.

Phoenix builds Matter findings from the map the Matter server keeps, without contacting the devices. These findings name Thread routers that other devices depend on, and devices that have only weak links. They also name devices the Matter server can't reach while their entities still show values.

If there's no map, or it's more than 30 days old, Phoenix reports the Matter network as not mapped. To map it, select **{{label:health.mapMatter}}** and approve the request while at least seven minutes of Health access are left. Mapping asks every Matter device for its neighbors, so the Thread mesh is busier while it runs.

## Z-Wave {#zwave}

Phoenix builds Z-Wave findings from what Z-Wave JS records about normal traffic, without contacting the devices. That includes each device's status, signal strength, dropped messages, and the route its last messages took.

A dead device is one Z-Wave JS can't reach. Check its power, then ping it from its device page in Home Assistant. If Z-Wave JS hasn't heard from a dead device for 14 days, the finding shows **{{label:health.removeFailed}}**. Select the button and approve the request only if you're ready to pair the device again to bring it back.

If several devices route their messages through one device, the finding lists the devices that lose their route if that device fails. Add another mains-powered Z-Wave device near it. When devices are dead because the device they route through is dead, Phoenix reports them in one finding on that device.

For a weak or failing link, select **{{label:health.rebuildRoutes}}** and approve the request.

For a device whose interview didn't finish, select **{{label:health.reinterviewZwave}}** and approve the request. On a battery device, the interview starts the next time the device wakes up.

**{{label:health.removeFailed}}**, **{{label:health.rebuildRoutes}}**, and **{{label:health.reinterviewZwave}}** each need at least four minutes of Health access left when you approve them. If time is short, select **{{label:health.accessExtend}}** first.

A controller that drops many messages often picks up interference from a USB 3 port. That can be the port it's plugged into or one next to it. Plug the controller into a short USB extension cable so it sits away from the computer.
