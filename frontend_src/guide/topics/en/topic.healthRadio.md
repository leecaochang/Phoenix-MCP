---
{ "id": "topic.healthRadio", "title": "Radio Network Checks", "parent": "workspace.health", "order": 11, "keywords": ["radio", "wireless", "mesh"], "sectionKeywords": { "zigbee": ["mesh", "router", "link quality", "map the mesh", "Zigbee2MQTT", "ZHA", "availability", "offline reporting", "MQTT broker"], "thread-and-matter": ["border router", "preferred network", "make preferred", "Matter map", "map the Matter network", "credentials"] } }
---
The {{label:health.sectionRadio}} section of a scan checks your Zigbee, Thread, and Matter networks.

## Zigbee {#zigbee}

For a router other devices depend on, the finding lists the devices that lose their path to the coordinator if that router fails. For a weak link, it shows the device's best link quality, from 0 to 255. Move the device, or add a mains-powered router near it.

ZHA usually keeps its own map of the mesh, but Zigbee2MQTT doesn't. With Zigbee2MQTT, Phoenix can't find routers other devices depend on or weak links until you map the mesh. Phoenix uses each map until it's more than 30 days old.

If Phoenix reports that the mesh isn't mapped, select **{{label:health.mapMesh}}** and approve the request. Mapping slows the mesh while it runs, for a few minutes on a large mesh.

Mapping starts only if at least seven minutes of Health access are left when you approve it. If time is short, select **{{label:health.accessExtend}}** first.

If Zigbee2MQTT doesn't report offline devices, Home Assistant keeps showing a dead plug or light in its last state. To turn on offline reporting, select **{{label:health.turnOnAvailability}}** and approve the request when a minute without Zigbee devices doesn't matter. Approving it restarts Zigbee2MQTT and needs at least five minutes of Health access left.

If messages pile up waiting for the MQTT broker, Home Assistant sees changes late. Check the broker.

## Thread and Matter {#thread-and-matter}

A Thread finding comes from the Thread networks Home Assistant has credentials for and the border routers it finds on your local network. Phoenix reads these without sending anything to the network. Matter adds Thread devices only on the preferred network, and reaches them only through that network's border routers.

If there's no preferred network and Home Assistant has credentials for only one, select **{{label:health.makePreferred}}** and approve the request. New Thread devices join the preferred network, and devices already on another Thread network stay there.

With more than one network, the agent asks you which one to make preferred. Fix the other Thread findings in Home Assistant or in the border routers' own apps.

Phoenix builds Matter findings from the map the Matter server keeps, without contacting the devices. They name Thread routers other devices depend on, devices with only weak links, and devices the Matter server can't reach while their entities still show values.

If there's no map, or it's more than 30 days old, Phoenix reports the Matter network as not mapped. To map it, select **{{label:health.mapMatter}}** and approve the request while at least five minutes of Health access are left. Mapping asks every Matter device for its neighbors, so the Thread mesh is busier while it runs.
