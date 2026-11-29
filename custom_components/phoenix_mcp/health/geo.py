"""Where a sign-in address is: country and network owner, looked up at home.

DB-IP's free Lite databases (Creative Commons Attribution 4.0; the Guide credits DB-IP where it
describes sign-in places) are downloaded once a month into Home Assistant's cache folder, which backups
leave out, and read with MaxMind's open-source reader. Only that download goes outside, and only
while the outside lookups are on; a sign-in address never leaves the home. A failed download is
tried again after a day, and the files already kept stay in use meanwhile.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import gzip
import io
import ipaddress
import logging
import os
from typing import Any

from homeassistant.core import HomeAssistant

from .outside import GEO_HOST, OutsideError, fetch, kill_switch_on

_LOGGER = logging.getLogger(__name__)

# The two Lite databases by kind, as DB-IP names each month's file.
GEO_FILES = {"country": "dbip-country-lite-{month}.mmdb.gz", "asn": "dbip-asn-lite-{month}.mmdb.gz"}
GEO_MAX_BYTES = 20_000_000
GEO_MAX_UNPACKED_BYTES = 80_000_000
GEO_RETRY = timedelta(days=1)
GEO_CREDIT_URL = "https://db-ip.com"
# Network owners that run data centres, clouds or VPNs, by a fragment of the name DB-IP gives. A home
# or mobile connection never matches; a sign-in through one, new for the home, ranks higher.
HOSTING_NETWORKS = (
    "amazon", "google llc", "google cloud", "microsoft", "digitalocean", "linode", "akamai", "ovh", "hetzner",
    "oracle", "alibaba", "tencent", "vultr", "choopa", "contabo", "leaseweb", "m247", "scaleway", "ionos",
    "hostinger", "cloudflare", "datacamp", "g-core", "psychz", "quadranet", "colocrossing", "upcloud", "netcup",
    "kamatera", "rackspace", "ibm cloud", "huawei cloud", "packethub", "hostwinds", "servers.com",
)


def hosting_network(name: Any) -> bool:
    """Whether a network owner runs data centres, clouds or VPNs, by its name."""
    lowered = str(name or "").lower()
    return bool(lowered) and any(fragment in lowered for fragment in HOSTING_NETWORKS)


def geo_dir(hass: HomeAssistant) -> str:
    return hass.config.cache_path("phoenix_mcp", "geo")


def _paths(hass: HomeAssistant) -> dict[str, str]:
    return {kind: os.path.join(geo_dir(hass), f"{kind}.mmdb") for kind in GEO_FILES}


def _months(now: datetime) -> list[str]:
    """This month, then last month: a month's files appear a little after it starts."""
    first = now.replace(day=1)
    return [first.strftime("%Y-%m"), (first - timedelta(days=1)).strftime("%Y-%m")]


def _unpack(raw: bytes) -> bytes:
    out = bytearray()
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as packed:
        while chunk := packed.read(1 << 20):
            out.extend(chunk)
            if len(out) > GEO_MAX_UNPACKED_BYTES:
                raise OutsideError("a location database unpacks larger than allowed")
    return bytes(out)


def _install(directory: str, files: dict[str, bytes]) -> None:
    """Check each database opens, then put them in place together; runs in the executor."""
    # Local: a requirement from the manifest, read only when locations are looked up.
    import maxminddb

    os.makedirs(directory, exist_ok=True)
    staged = {}
    for kind, raw in files.items():
        data = _unpack(raw)
        try:
            maxminddb.open_database(io.BytesIO(data), maxminddb.MODE_FD).close()
        except maxminddb.InvalidDatabaseError as err:
            raise OutsideError(f"the {kind} download is not a location database") from err
        path = os.path.join(directory, f"{kind}.mmdb.new")
        with open(path, "wb") as handle:
            handle.write(data)
        staged[kind] = path
    for kind, path in staged.items():
        os.replace(path, os.path.join(directory, f"{kind}.mmdb"))


async def ensure_databases(hass: HomeAssistant, store: Any, now: datetime) -> bool:
    """Whether location databases are ready, fetching this month's when the kept ones are older."""
    state = store.geo
    paths = _paths(hass)
    have = await hass.async_add_executor_job(lambda: all(os.path.isfile(path) for path in paths.values()))
    months = _months(now)
    if have and state.get("month") in months:
        return True
    tried = state.get("tried")
    # Under the kill switch nothing is downloaded and no attempt is counted, so the first
    # lookup after it is turned off fetches straight away.
    if kill_switch_on(hass) or (tried and now - datetime.fromisoformat(tried) < GEO_RETRY):
        return have
    state["tried"] = now.isoformat()
    for month in months:
        try:
            files = {kind: await fetch(hass, f"https://{GEO_HOST}/free/{name.format(month=month)}",
                                       max_bytes=GEO_MAX_BYTES) for kind, name in GEO_FILES.items()}
            await hass.async_add_executor_job(_install, geo_dir(hass), files)
        except (OutsideError, OSError, ValueError, EOFError) as err:
            _LOGGER.debug("Location databases for %s could not be fetched: %s", month, err)
            continue
        state["month"] = month
        return True
    return have


def _record(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _lookup(paths: dict[str, str], addresses: list[str]) -> dict[str, dict[str, Any]]:
    """Country code and network owner of each public address; runs in the executor."""
    # Local: a requirement from the manifest, read only when locations are looked up.
    import maxminddb

    found: dict[str, dict[str, Any]] = {}
    with maxminddb.open_database(paths["country"]) as countries, maxminddb.open_database(paths["asn"]) as network_db:
        for address in addresses:
            try:
                ipaddress.ip_address(address)
            except ValueError:
                continue
            country = _record(countries.get(address))
            network = _record(network_db.get(address))
            place = {key: value for key, value in (
                ("country", _record(country.get("country")).get("iso_code")),
                ("network", network.get("autonomous_system_organization")),
                ("asn", network.get("autonomous_system_number")),
            ) if value}
            if place:
                found[address] = place
    return found


async def locate(hass: HomeAssistant, store: Any, now: datetime, addresses: list[str]) -> dict[str, dict[str, Any]]:
    """Where each address is, or nothing when the databases are not ready."""
    if not addresses or not await ensure_databases(hass, store, now):
        return {}
    try:
        return await hass.async_add_executor_job(_lookup, _paths(hass), addresses)
    except (OSError, ValueError, RuntimeError):  # RuntimeError: maxminddb's InvalidDatabaseError
        _LOGGER.debug("Location databases could not be read", exc_info=True)
        return {}
