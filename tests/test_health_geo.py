"""Sign-in locations from DB-IP's databases, looked up at home.

The databases are fetched once a month into Home Assistant's cache folder (last month's when this
month's is not out yet), checked with the real maxminddb reader before they replace the kept ones,
and a failed download waits a day while the kept files stay in use. Sign-in and access findings gain
the country and network owner of each public address only while the outside lookups are on; a cloud
model sees the country and network with the address masked.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import os
import sys
from types import SimpleNamespace

from homeassistant.core import HomeAssistant
import pytest

from custom_components.phoenix_mcp.health import geo, outside, security
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.store import HealthStore

NOW = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
OUTSIDE = "81.2.69.160"


class _Reader:
    """A stand-in for maxminddb's reader: records by address, as DB-IP's files hold them."""

    def __init__(self, records: dict[str, dict]) -> None:
        self.records = records

    def get(self, address):
        return self.records.get(address)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def _fake_reader(monkeypatch, by_file: dict[str, dict[str, dict]]):
    """maxminddb as the lookup imports it: each database file answers its own records."""
    def open_database(path, _mode=None):
        name = os.path.basename(str(path)) if isinstance(path, str) else "upload"
        return _Reader(by_file.get(name, {}))

    fake = SimpleNamespace(open_database=open_database, MODE_FD=0, InvalidDatabaseError=RuntimeError)
    monkeypatch.setitem(sys.modules, "maxminddb", fake)


def _site(served: dict[str, bytes]):
    asked: list[str] = []

    async def fetch(_hass, url, *, max_bytes, body=None):
        asked.append(url)
        if url not in served:
            raise outside.OutsideError("404")
        return served[url]

    return fetch, asked


def _files(month: str) -> dict[str, bytes]:
    return {f"https://download.db-ip.com/free/dbip-{kind}-lite-{month}.mmdb.gz": gzip.compress(kind.encode())
            for kind in ("country", "asn")}


def test_db_ip_is_an_allowed_host():
    assert "download.db-ip.com" in outside.OUTSIDE_HOSTS


async def test_this_month_s_databases_are_fetched_once_and_kept(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    _fake_reader(monkeypatch, {})
    fetch, asked = _site(_files("2026-11"))
    monkeypatch.setattr(geo, "fetch", fetch)
    store = HealthStore()
    assert await geo.ensure_databases(hass, store, NOW) is True
    assert store.geo["month"] == "2026-11"
    assert sorted(os.listdir(geo.geo_dir(hass))) == ["asn.mmdb", "country.mmdb"]
    assert geo.geo_dir(hass).startswith(os.path.join(str(tmp_path), ".cache"))
    asked.clear()
    assert await geo.ensure_databases(hass, store, NOW + timedelta(days=3)) is True
    assert asked == []


async def test_last_month_s_databases_serve_until_this_month_s_are_out(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    _fake_reader(monkeypatch, {})
    fetch, _asked = _site(_files("2026-10"))
    monkeypatch.setattr(geo, "fetch", fetch)
    store = HealthStore()
    assert await geo.ensure_databases(hass, store, NOW) is True and store.geo["month"] == "2026-10"


async def test_a_failed_download_waits_a_day_and_kept_files_stay_in_use(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    _fake_reader(monkeypatch, {})
    store = HealthStore()
    fetch, asked = _site({})
    monkeypatch.setattr(geo, "fetch", fetch)
    assert await geo.ensure_databases(hass, store, NOW) is False
    asked.clear()
    assert await geo.ensure_databases(hass, store, NOW + timedelta(hours=5)) is False
    assert asked == []
    # Files from an earlier month stay in use while the new month cannot be had.
    good, _ = _site(_files("2026-09"))
    monkeypatch.setattr(geo, "fetch", good)
    store.geo = {}
    assert await geo.ensure_databases(hass, store, datetime(2026, 9, 10, tzinfo=timezone.utc)) is True
    monkeypatch.setattr(geo, "fetch", fetch)
    assert await geo.ensure_databases(hass, store, NOW) is True


def test_a_download_that_is_not_a_location_database_never_replaces_the_kept_one(tmp_path):
    # The real maxminddb reader refuses it before anything is written.
    with pytest.raises(outside.OutsideError):
        geo._install(str(tmp_path), {"country": gzip.compress(b"not a database"), "asn": gzip.compress(b"x")})
    assert os.listdir(tmp_path) == []


def test_a_download_that_unpacks_too_large_is_refused(monkeypatch):
    monkeypatch.setattr(geo, "GEO_MAX_UNPACKED_BYTES", 10)
    with pytest.raises(outside.OutsideError):
        geo._unpack(gzip.compress(b"x" * 100))


def test_each_public_address_gets_its_country_and_network(monkeypatch, tmp_path):
    _fake_reader(monkeypatch, {
        "country.mmdb": {OUTSIDE: {"country": {"iso_code": "GB", "names": {"en": "United Kingdom"}}}},
        "asn.mmdb": {OUTSIDE: {"autonomous_system_number": 20712, "autonomous_system_organization": "Andrews & Arnold Ltd"},
                     "81.2.69.192": {"autonomous_system_number": 1}},
    })
    paths = {"country": str(tmp_path / "country.mmdb"), "asn": str(tmp_path / "asn.mmdb")}
    found = geo._lookup(paths, [OUTSIDE, "81.2.69.192", "192.168.1.5", "not an address"])
    assert found == {OUTSIDE: {"country": "GB", "network": "Andrews & Arnold Ltd", "asn": 20712},
                     "81.2.69.192": {"asn": 1}}


def _ctx(hass: HomeAssistant, store: HealthStore):
    return SimpleNamespace(hass=hass, now=NOW, data=SimpleNamespace(health_store=store))


async def test_findings_gain_locations_only_while_outside_lookups_are_on(hass: HomeAssistant, monkeypatch):
    asked: list[list[str]] = []

    async def locate(_hass, _store, _now, addresses):
        asked.append(addresses)
        return {OUTSIDE: {"country": "GB", "network": "Andrews & Arnold Ltd", "asn": 20712}}

    monkeypatch.setattr(security, "locate", locate)
    store = HealthStore()
    failed = Finding("signin", "signin_failed", "medium", "system", "failed_signins", "Home Assistant",
                     evidence={"addresses": [OUTSIDE, "192.168.1.20"]})
    place = Finding("signin", "signin_new_place", "medium", "user", f"u1:{OUTSIDE}", "Ann", evidence={"address": OUTSIDE})
    await security._locate(_ctx(hass, store), [failed, place])
    assert asked == [] and "locations" not in failed.evidence
    store.settings.sections["outside"] = True
    await security._locate(_ctx(hass, store), [failed, place])
    assert asked == [[OUTSIDE]]  # private addresses are never looked up
    assert failed.evidence["locations"] == [{"address": OUTSIDE, "country": "GB", "network": "Andrews & Arnold Ltd",
                                             "asn": 20712}]
    assert place.evidence["location"] == {"country": "GB", "network": "Andrews & Arnold Ltd", "asn": 20712}


def test_a_cloud_model_sees_the_country_and_network_but_not_the_address():
    finding = {"section": "signin", "object_kind": "system", "name": "Home Assistant",
               "evidence": {"addresses": [OUTSIDE], "locations": [{"address": OUTSIDE, "country": "GB", "network": "AAISP"}],
                            "location": {"country": "GB", "network": "AAISP"}}}
    evidence = security.masked(finding)["evidence"]
    assert evidence["locations"] == [{"address": "public address 1", "country": "GB", "network": "AAISP"}]
    assert evidence["location"] == {"country": "GB", "network": "AAISP"}
    assert OUTSIDE not in repr(evidence)
