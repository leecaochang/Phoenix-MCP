"""Sign-in locations from DB-IP's databases, looked up at home.

The databases are fetched once a month into Home Assistant's cache folder (last month's when this
month's is not out yet), checked with the real maxminddb reader before they replace the kept ones,
and a failed download waits a day while the kept files stay in use; last month's files serve while
this month's is tried daily, a database whose lookups fail is refused without leaving a staged file,
and a slow download ends at one limit for both files. Locations that cannot be had count as not
checked. Sign-in and access findings gain
the country and network owner of each public address only while the outside lookups are on; a cloud
model sees the country and network with the address masked.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import gzip
import os
import sys
from types import SimpleNamespace

import asyncio

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN, HEALTH_STORAGE_KEY
from custom_components.phoenix_mcp.durable_storage import DurableStore
from custom_components.phoenix_mcp.health import geo, outside, security
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.store import HealthStore

NOW = datetime(2026, 11, 23, 9, 0, tzinfo=timezone.utc)
OUTSIDE = "81.2.69.160"


@pytest.fixture(autouse=True)
def phoenix_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Phoenix is installed: a download completing after its removal installs nothing."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    return entry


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

    async def fetch(_hass, url, *, max_bytes, body=None, seconds=None):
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


async def test_the_download_record_is_saved_under_the_health_lock(hass: HomeAssistant, tmp_path, monkeypatch):
    """The month kept and the last attempt survive a restart, and wait for other Health changes."""
    hass.config.config_dir = str(tmp_path)
    _fake_reader(monkeypatch, {})
    fetch, _asked = _site(_files("2026-11"))
    monkeypatch.setattr(geo, "fetch", fetch)
    store = HealthStore(DurableStore(hass, 1, HEALTH_STORAGE_KEY))
    async with store.lock:
        download = asyncio.create_task(geo.ensure_databases(hass, store, NOW))
        await asyncio.sleep(0.05)
        assert store.geo == {} and not download.done()
    assert await download is True
    reloaded = HealthStore(DurableStore(hass, 1, HEALTH_STORAGE_KEY))
    await reloaded.async_load()
    assert reloaded.geo == {"tried": NOW.isoformat(), "month": "2026-11"}


async def test_removal_during_a_download_leaves_no_cache(hass: HomeAssistant, enable_custom_integrations,
                                                         phoenix_entry, monkeypatch, tmp_path):
    """A download that finishes after Phoenix is removed does not bring the cache folder back."""
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await hass.config_entries.async_setup(phoenix_entry.entry_id)
    await hass.async_block_till_done()
    data = hass.data[DOMAIN]
    release = asyncio.Event()

    async def slow_fetch(_hass, url, *, max_bytes, body=None, seconds=None):
        await release.wait()
        return gzip.compress(b"not a database")

    def install_unchecked(directory, files):
        # What _install does once the databases check out: create the folder and put the files in place.
        os.makedirs(directory, exist_ok=True)
        for kind, raw in files.items():
            with open(os.path.join(directory, f"{kind}.mmdb"), "wb") as handle:
                handle.write(raw)

    monkeypatch.setattr(geo, "fetch", slow_fetch)
    monkeypatch.setattr(geo, "_install", install_unchecked)
    download = hass.async_create_task(geo.ensure_databases(hass, data.health_store, NOW))
    await asyncio.sleep(0.05)
    await hass.config_entries.async_remove(phoenix_entry.entry_id)
    release.set()
    assert await download is False
    await hass.async_block_till_done()
    assert not os.path.exists(hass.config.cache_path(DOMAIN))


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
    return SimpleNamespace(hass=hass, now=NOW, data=SimpleNamespace(health_store=store), shared={})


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
    await security._locate(_ctx(hass, store), [failed, place], "signin")
    assert asked == [] and "locations" not in failed.evidence
    store.settings.sections["outside"] = True
    await security._locate(_ctx(hass, store), [failed, place], "signin")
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


# Ranking by place ----------------------------------------------------------------------------------

USUAL = "81.2.69.10"


def _located(places: dict[str, dict]):
    async def locate(_hass, _store, _now, addresses):
        return {address: places[address] for address in addresses if address in places}
    return locate


def _place(address: str) -> Finding:
    return Finding("signin", "signin_new_place", "medium", "user", f"u1:{address}", "Ann", evidence={"address": address})


async def _ranked(hass: HomeAssistant, monkeypatch, places: dict[str, dict], finding: Finding, *, usual=(USUAL,)):
    monkeypatch.setattr(security, "locate", _located(places))
    store = HealthStore()
    store.settings.sections["outside"] = True
    store.signin_places = {"u1": {address: NOW.isoformat() for address in [*usual, finding.evidence["address"]]}}
    await security._locate(_ctx(hass, store), [finding], "signin")
    return finding


@pytest.mark.parametrize(("place", "unusual"), [
    ({"country": "GB", "network": "Home Broadband", "asn": 1}, None),  # same country, a home network
    ({"country": "FR", "network": "Home Broadband", "asn": 1}, ["new_country"]),
    ({"country": "GB", "network": "Hetzner Online GmbH", "asn": 24940}, ["data_centre"]),
    ({"country": "DE", "network": "Amazon.com, Inc.", "asn": 16509}, ["new_country", "data_centre"]),
    ({"country": "GB", "network": "Andrews & Arnold Ltd", "asn": 20712}, None),
])
async def test_a_new_place_in_a_new_country_or_data_centre_ranks_high(hass: HomeAssistant, monkeypatch, place, unusual):
    hass.config.country = "GB"
    finding = await _ranked(hass, monkeypatch, {USUAL: {"country": "GB", "network": "Home Broadband", "asn": 1},
                                                OUTSIDE: place}, _place(OUTSIDE))
    assert finding.evidence.get("unusual") == unusual
    assert finding.severity == ("high" if unusual else "medium")


async def test_a_proxy_the_home_always_signs_in_through_never_flags(hass: HomeAssistant, monkeypatch):
    hass.config.country = "GB"
    cloudflare = {"country": "GB", "network": "Cloudflare, Inc.", "asn": 13335}
    finding = await _ranked(hass, monkeypatch, {USUAL: cloudflare, OUTSIDE: cloudflare}, _place(OUTSIDE))
    assert "unusual" not in finding.evidence and finding.severity == "medium"


async def test_the_home_s_own_country_is_usual_even_before_any_remote_sign_in(hass: HomeAssistant, monkeypatch):
    hass.config.country = "GB"
    finding = await _ranked(hass, monkeypatch, {OUTSIDE: {"country": "GB", "network": "Mobile Co", "asn": 7}},
                            _place(OUTSIDE), usual=())
    assert "unusual" not in finding.evidence


async def test_failed_sign_ins_are_located_but_never_ranked_by_place(hass: HomeAssistant, monkeypatch):
    hass.config.country = "GB"
    failed = Finding("signin", "signin_failed", "medium", "system", "failed_signins", "Home Assistant",
                     evidence={"addresses": [OUTSIDE], "address": OUTSIDE})
    finding = await _ranked(hass, monkeypatch, {OUTSIDE: {"country": "RU", "network": "Amazon.com, Inc.", "asn": 16509}},
                            failed)
    assert finding.evidence["locations"][0]["country"] == "RU"
    assert "unusual" not in finding.evidence and finding.severity == "medium"


@pytest.mark.parametrize(("name", "hosting"), [("Google LLC", True), ("Microsoft Corporation", True),
                                                ("DigitalOcean, LLC", True), ("Google Fiber Inc.", False),
                                                ("Comcast Cable Communications", False), ("", False), (None, False)])
def test_hosting_networks_are_told_by_name(name, hosting):
    assert geo.hosting_network(name) is hosting


def test_a_database_whose_lookups_fail_is_refused_and_leaves_no_staged_file(tmp_path, monkeypatch):
    class Broken(_Reader):
        def get(self, address):
            raise RuntimeError("bad search tree")

    def open_database(source, _mode=None):
        return Broken({}) if source.getvalue() == b"asn" else _Reader({})

    monkeypatch.setitem(sys.modules, "maxminddb", SimpleNamespace(open_database=open_database, MODE_FD=0,
                                                                  InvalidDatabaseError=RuntimeError))
    with pytest.raises(outside.OutsideError):
        geo._install(str(tmp_path), {"country": gzip.compress(b"country"), "asn": gzip.compress(b"asn")})
    assert os.listdir(tmp_path) == []


async def test_last_month_s_files_serve_while_this_month_s_is_tried_daily(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    _fake_reader(monkeypatch, {})
    old, _ = _site(_files("2026-10"))
    monkeypatch.setattr(geo, "fetch", old)
    store = HealthStore()
    assert await geo.ensure_databases(hass, store, NOW) is True and store.geo["month"] == "2026-10"
    fetch, asked = _site(_files("2026-10"))
    monkeypatch.setattr(geo, "fetch", fetch)
    assert await geo.ensure_databases(hass, store, NOW + timedelta(days=1)) is True
    # Only this month's files are asked for; last month's are kept, not fetched again.
    assert asked == ["https://download.db-ip.com/free/dbip-country-lite-2026-11.mmdb.gz"]
    assert store.geo["month"] == "2026-10"
    fetch, _ = _site(_files("2026-11"))
    monkeypatch.setattr(geo, "fetch", fetch)
    assert await geo.ensure_databases(hass, store, NOW + timedelta(days=2)) is True and store.geo["month"] == "2026-11"


async def test_a_slow_download_ends_at_its_limit_and_tries_no_older_month(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    _fake_reader(monkeypatch, {})
    asked: list[tuple[str, object]] = []

    async def slow(_hass, url, *, max_bytes, body=None, seconds=None):
        asked.append((url, seconds))
        await asyncio.sleep(5)
        return b""

    monkeypatch.setattr(geo, "fetch", slow)
    monkeypatch.setattr(geo, "GEO_DOWNLOAD_SECONDS", 0.05)
    assert await geo.ensure_databases(hass, HealthStore(), NOW) is False
    # The limit covers both files together; each request only stops when its answer stalls.
    assert asked == [("https://download.db-ip.com/free/dbip-country-lite-2026-11.mmdb.gz", None)]


async def test_locations_that_cannot_be_had_count_as_not_checked(hass: HomeAssistant, monkeypatch):
    async def unavailable(_hass, _store, _now, _addresses):
        return None

    monkeypatch.setattr(security, "locate", unavailable)
    store = HealthStore()
    store.settings.sections["outside"] = True
    covers: dict = {}
    ctx = SimpleNamespace(hass=hass, now=NOW, data=SimpleNamespace(health_store=store), shared={},
                          cover=lambda name: covers.setdefault(name, Coverage()))
    await security._locate(ctx, [_place(OUTSIDE)], "signin")
    assert covers["signin"].not_checked == 1


async def test_a_damaged_gzip_download_keeps_what_was_there(hass, monkeypatch):
    damaged = bytearray(gzip.compress(os.urandom(5000) * 50))
    for index in range(40, 80):
        damaged[index] ^= 0xFF

    async def fetch(_hass, _url, *, max_bytes, seconds=None, body=None):
        return bytes(damaged)

    monkeypatch.setattr(geo, "fetch", fetch)
    assert await geo.ensure_databases(hass, HealthStore(), utcnow()) is False


@pytest.mark.parametrize("tried", [None, 5, "yesterday", "2026-12-10T00:00:00"])
async def test_a_request_that_went_away_uses_up_no_attempt(hass, monkeypatch, tried):
    """And a damaged or unzoned saved time counts as never tried."""
    store, started, fetched = HealthStore(), asyncio.Event(), []
    store.geo = {"tried": tried}

    async def fetch(_hass, url, *, max_bytes, seconds=None, body=None):
        fetched.append(url)
        started.set()
        await asyncio.Future()

    monkeypatch.setattr(geo, "fetch", fetch)
    for minutes in (0, 5):
        started.clear()
        task = asyncio.create_task(geo.ensure_databases(hass, store, utcnow() + timedelta(minutes=minutes)))
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert len(fetched) == 2
