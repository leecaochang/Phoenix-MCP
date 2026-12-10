"""Where a sign-in address is: country and network owner, looked up at home.

DB-IP's free Lite databases (Creative Commons Attribution 4.0; the Guide credits DB-IP where it
describes sign-in places) are downloaded once a month into Home Assistant's cache folder, which backups
leave out, and read with MaxMind's open-source reader. Only that download goes outside, and only
while the outside lookups are on; a sign-in address never leaves the home. A failed download is
tried again after a day, and the files already kept stay in use meanwhile.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import gzip
import io
import ipaddress
import logging
import os
import zlib
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import DOMAIN
from ..durable_storage import DurableStorageError
from .outside import GEO_HOST, OutsideError, fetch, kill_switch_on

_LOGGER = logging.getLogger(__name__)

# The two Lite databases by kind, as DB-IP names each month's file.
GEO_FILES = {"country": "dbip-country-lite-{month}.mmdb.gz", "asn": "dbip-asn-lite-{month}.mmdb.gz"}
GEO_MAX_BYTES = 20_000_000
GEO_MAX_UNPACKED_BYTES = 80_000_000
GEO_RETRY = timedelta(days=1)
# Both files of a month together, about 10 MB: enough for a slow link, within the Health section's
# own time limit. An answer that stops arriving ends sooner (outside.FETCH_SECONDS).
GEO_DOWNLOAD_SECONDS = 60
# One public address looked up in a new database before it replaces the kept one.
_PROBE_ADDRESS = "8.8.8.8"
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
    """Check each database opens and answers a lookup, then put them in place together; runs in the
    executor. A refused or failed install leaves no staged file behind."""
    # Local: a requirement from the manifest, read only when locations are looked up.
    import maxminddb

    os.makedirs(directory, exist_ok=True)
    staged: dict[str, str] = {}
    try:
        for kind, raw in files.items():
            data = _unpack(raw)
            try:
                reader = maxminddb.open_database(io.BytesIO(data), maxminddb.MODE_FD)
                try:
                    reader.get(_PROBE_ADDRESS)
                finally:
                    reader.close()
            except (maxminddb.InvalidDatabaseError, ValueError) as err:
                raise OutsideError(f"the {kind} download is not a location database") from err
            path = os.path.join(directory, f"{kind}.mmdb.new")
            staged[kind] = path
            with open(path, "wb") as handle:
                handle.write(data)
        for kind, path in list(staged.items()):
            os.replace(path, os.path.join(directory, f"{kind}.mmdb"))
            staged.pop(kind)
    finally:
        for path in staged.values():
            try:
                os.remove(path)
            except OSError:
                pass


async def _remember(store: Any, key: str, value: str) -> None:
    """Record one download fact in the Health store and save it; a failed save keeps it in memory."""
    async with store.lock:
        store.geo[key] = value
        try:
            await store.async_save()
        except DurableStorageError:
            _LOGGER.debug("The location download record could not be saved")


async def ensure_databases(hass: HomeAssistant, store: Any, now: datetime) -> bool:
    """Whether location databases are ready, fetching this month's when the kept ones are older.

    Last month's files serve until this month's are out, which is tried again daily meanwhile.
    Nothing is installed once Phoenix is removed, whose removal deletes the cache folder.
    """
    paths = _paths(hass)
    have = await hass.async_add_executor_job(lambda: all(os.path.isfile(path) for path in paths.values()))
    months = _months(now)
    kept = store.geo.get("month") if have else None
    if kept == months[0]:
        return True
    tried = _parsed(store.geo.get("tried"))
    # Under the kill switch nothing is downloaded and no attempt is counted, so the first
    # lookup after it is turned off fetches straight away.
    if kill_switch_on(hass) or (tried and now - tried < GEO_RETRY):
        return have
    try:
        return await _download(hass, store, months, kept, have, fetch)
    finally:
        # A request that went away tried nothing, so the next one may download today.
        task = asyncio.current_task()
        if task is None or not task.cancelling():
            await _remember(store, "tried", now.isoformat())


def _parsed(stamp: Any) -> datetime | None:
    """A saved time with its zone, or None for one a hand edit damaged."""
    try:
        parsed = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


async def _download(hass: HomeAssistant, store: Any, months: Any, kept: Any, have: bool, fetch: Any) -> bool:
    """Fetch and install the newest month's files on offer; whether any month's files are in place."""
    for month in months:
        if month == kept:
            return True
        try:
            async with asyncio.timeout(GEO_DOWNLOAD_SECONDS):
                files = {kind: await fetch(hass, f"https://{GEO_HOST}/free/{name.format(month=month)}",
                                           max_bytes=GEO_MAX_BYTES, seconds=None)
                         for kind, name in GEO_FILES.items()}
            if not hass.config_entries.async_entries(DOMAIN):
                return False
            await hass.async_add_executor_job(_install, geo_dir(hass), files)
        except TimeoutError:
            # Too slow a link: an older month's files would come no faster.
            _LOGGER.info("Location databases for %s took longer than %s seconds to download", month,
                         GEO_DOWNLOAD_SECONDS)
            return have
        except (OutsideError, OSError, ValueError, EOFError, zlib.error) as err:
            _LOGGER.debug("Location databases for %s could not be fetched: %s", month, err)
            continue
        await _remember(store, "month", month)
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


async def locate(hass: HomeAssistant, store: Any, now: datetime,
                 addresses: list[str]) -> dict[str, dict[str, Any]] | None:
    """Where each address is; None when the databases are not ready or cannot be read, so the caller
    can say the locations are missing rather than show none."""
    if not addresses:
        return {}
    if not await ensure_databases(hass, store, now):
        return None
    try:
        return await hass.async_add_executor_job(_lookup, _paths(hass), addresses)
    except (OSError, ValueError, RuntimeError):  # RuntimeError: maxminddb's InvalidDatabaseError
        _LOGGER.info("Location databases could not be read", exc_info=True)
        return None
