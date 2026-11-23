# Matter node fixtures

Four node dumps from Home Assistant Core's own Matter tests (`tests/components/matter/fixtures/nodes/`, tag 2026.11.2, Apache License 2.0), unchanged: an Eve Energy plug (a Thread router), an Eve Door contact sensor (a sleepy Thread device), a mock on/off light, and a FRITZ!Smart Gateway bridge on Wi-Fi with bridged devices. `tests/test_matter_tools.py` loads them into Home Assistant's real Matter integration with a mocked Matter client, as Core's tests do.
