# Z-Wave JS node fixtures

Seven state dumps from Home Assistant Core's own Z-Wave JS tests (`tests/components/zwave_js/fixtures/`, tag 2026.11.2, Apache License 2.0), unchanged: the controller and its node, an Aeotec Smart Switch 6 (a mains repeater), a GE in-wall dimmer, an Ecolink door sensor (battery), a HANK binary switch, and a basic sensor. `tests/test_zwave_tools.py` gives them names, statuses and the statistics Z-Wave JS keeps, then loads them into Home Assistant's real Z-Wave JS integration with a mocked client, as Core's tests do.
