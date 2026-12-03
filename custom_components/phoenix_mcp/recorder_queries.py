"""Bounded time, cursor, retention, and response helpers for Recorder tools."""

from __future__ import annotations

from calendar import monthrange
import csv
from dataclasses import dataclass
import io
import json
import logging
import math
import time
from datetime import datetime, timedelta
from collections.abc import Mapping
from typing import Any, Literal, cast

from awesomeversion import AwesomeVersion
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.util import dt as dt_util
from homeassistant.core import HomeAssistant

from .helpers import parse_time_param
from .time_text import parse_datetime

_LOGGER = logging.getLogger(__name__)

DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
MAX_SIGNIFICANT_STATES_RANGE = timedelta(days=7)

STATISTIC_PERIOD_LIMITS = {
    "5minute": 1000,
    "hour": 1000,
    "day": 366,
    "week": 52,
    "month": 12,
    "year": 1,
}


@dataclass(frozen=True, slots=True)
class RecorderWindow:
    """A validated requested range and the page position within it."""

    start: datetime
    end: datetime
    page_start: datetime
    limit: int


def _as_utc(value: datetime) -> datetime:
    """Normalize an aware timestamp to UTC; a naive one raises ValueError."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone.")
    return dt_util.as_utc(value)


def parse_recorder_window(
    args: dict[str, Any], *, default_range: timedelta, now: datetime | None = None
) -> RecorderWindow:
    """Parse the shared Recorder range, cursor and limit inputs.

    Raises ValueError with a client-safe message on a malformed or
    inconsistent value.
    """
    effective_now = _as_utc(now or dt_util.utcnow())
    end = effective_now
    if args.get("end_time"):
        try:
            end = _as_utc(parse_time_param(args["end_time"]))
        except (TypeError, ValueError) as err:
            raise ValueError(f"Invalid end_time format. {err}") from err

    start = end - default_range
    if args.get("start_time"):
        try:
            start = _as_utc(parse_time_param(args["start_time"]))
        except (TypeError, ValueError) as err:
            raise ValueError(f"Invalid start_time format. {err}") from err
    if start >= end:
        raise ValueError(
            "start_time must be earlier than end_time. A relative time such as 7d means 7 days ago."
        )

    page_start = start
    if args.get("cursor"):
        try:
            raw_cursor = args["cursor"]
            parsed_cursor = parse_datetime(raw_cursor) if isinstance(raw_cursor, str) else None
            if parsed_cursor is None:
                raise ValueError
            page_start = _as_utc(parsed_cursor)
        except (TypeError, ValueError) as err:
            raise ValueError("Invalid cursor format.") from err
        if not start <= page_start < end:
            raise ValueError("cursor must fall within the requested time range.")

    raw_limit = args.get("limit", DEFAULT_LIMIT)
    if isinstance(raw_limit, bool) or not isinstance(raw_limit, int):
        raise ValueError("limit must be an integer.")
    if not 1 <= raw_limit <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}.")
    return RecorderWindow(start=start, end=end, page_start=page_start, limit=raw_limit)


NEWEST_PAGE_MAX_PROBES = 40


async def newest_page(fetch: Any, start: datetime, end: datetime, limit: int) -> tuple[list[Any], bool]:
    """Return the newest rows in (start, end), oldest first, without unbounded reads.
    ``fetch(lower, end, n)`` returns at most n ascending rows after lower. Narrows lower by
    bisection, each probe capped at limit + 1. Returns (rows, has_more); more means older
    rows.
    """
    rows = await fetch(start, end, limit + 1)
    if len(rows) <= limit:
        return rows, False
    too_wide, fits = start, end
    best: list[Any] = []
    for _ in range(NEWEST_PAGE_MAX_PROBES):
        middle = too_wide + (fits - too_wide) / 2
        if middle in (too_wide, fits):
            break
        rows = await fetch(middle, end, limit + 1)
        if len(rows) > limit:
            too_wide = middle
        else:
            fits, best = middle, rows
            if len(rows) == limit:
                break
    return best, True


_EPOCH = datetime(1970, 1, 1, tzinfo=dt_util.UTC)
_MICROSECOND = timedelta(microseconds=1)


def to_us(value: datetime) -> int:
    return (dt_util.as_utc(value) - _EPOCH) // _MICROSECOND


def from_us(value: int) -> datetime:
    return _EPOCH + timedelta(microseconds=value)


def ceil_us(timestamp: float) -> int:
    """Return the smallest microsecond n with n / 1_000_000 >= a stored Recorder timestamp.

    A lower bound of from_us(n) excludes exactly the rows whose ceil_us is n or less.
    """
    stamp = math.ceil(timestamp * 1_000_000)
    while (stamp - 1) / 1_000_000 >= timestamp:
        stamp -= 1
    while stamp / 1_000_000 < timestamp:
        stamp += 1
    return stamp


def floor_us(timestamp: float) -> int:
    """The largest microsecond n with n / 1_000_000 <= a stored Recorder timestamp.

    An exclusive upper bound of from_us(n) keeps exactly the rows whose floor_us
    is below n.
    """
    stamp = math.floor(timestamp * 1_000_000)
    while (stamp + 1) / 1_000_000 <= timestamp:
        stamp += 1
    while stamp / 1_000_000 > timestamp:
        stamp -= 1
    return stamp


def row_timestamp(state: Any) -> float | None:
    """The stored last_updated float Core's range filters compare, or None if absent."""
    value = getattr(state, "last_updated_timestamp", None)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    stamp = state_timestamp(dict(state.as_dict()) if hasattr(state, "as_dict") else dict(state))
    return stamp.timestamp() if stamp is not None else None


def forward_page_end(stamps: list[float], limit: int) -> int | None:
    """Return how many rows an oldest-first page returns when later rows follow, or None."""
    for count in range(min(limit, len(stamps) - 1), 0, -1):
        if ceil_us(stamps[count - 1]) < ceil_us(stamps[count]):
            return count
    return None


def backward_page_start(stamps: list[float], limit: int) -> int | None:
    """Return the oldest row index of a newest-first page when older rows remain, or None."""
    for index in range(max(1, len(stamps) - limit), len(stamps)):
        if floor_us(stamps[index]) > floor_us(stamps[index - 1]):
            return index
    return None


def iso_utc(value: datetime) -> str:
    return dt_util.as_utc(value).isoformat()


def state_timestamp(row: Mapping[str, Any]) -> datetime | None:
    """Return the row's last_changed (else last_updated) as UTC, or None if absent or unparsable."""
    value = row.get("last_changed") or row.get("last_updated")
    if isinstance(value, datetime):
        return _as_utc(value)
    if isinstance(value, str):
        try:
            return _as_utc(parse_time_param(value))
        except ValueError:
            return None
    return None


def statistic_timestamp(row: Mapping[str, Any]) -> datetime | None:
    """Return the bucket `start` (datetime, epoch seconds or ISO string) as UTC, or None if unparsable."""
    value = row.get("start")
    if isinstance(value, datetime):
        return _as_utc(value)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=dt_util.UTC)
    if isinstance(value, str):
        try:
            return _as_utc(parse_time_param(value))
        except ValueError:
            return None
    return None


def retention_metadata(
    kind: Literal["short_term", "long_term"], keep_days: int, oldest: datetime | None = None
) -> dict[str, Any]:
    """Describe which Recorder store backs a response, with its oldest stored state when known."""
    if kind == "short_term":
        return {"kind": kind, "configured_days": keep_days,
                **({"oldest_stored_state": iso_utc(oldest)} if oldest is not None else {})}
    return {"kind": kind}


def retention_warnings(
    kind: Literal["short_term", "long_term"], start: datetime, keep_days: int, now: datetime,
    oldest: datetime | None = None,
) -> list[str]:
    """Warn when a short-term request starts before what the Recorder holds.

    With the oldest stored state known, that decides; otherwise the configured retention does.
    """
    if kind != "short_term":
        return []
    if oldest is not None:
        if start < oldest:
            return [f"The Recorder's oldest stored state is from {iso_utc(oldest)}; it holds nothing earlier."]
        return []
    if start < now - timedelta(days=keep_days):
        return [
            f"The requested start is older than the configured {keep_days}-day short-term Recorder retention; earlier data may be unavailable."
        ]
    return []


def read_oldest_state(hass: HomeAssistant) -> datetime | None:
    """The time of the Recorder's oldest stored state, or None when it holds none. Recorder executor only."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder.queries import find_oldest_state
    from homeassistant.components.recorder.util import session_scope

    with session_scope(hass=hass, read_only=True) as session:
        stamp = session.execute(find_oldest_state()).scalar()
    return datetime.fromtimestamp(stamp, tz=dt_util.UTC) if isinstance(stamp, (int, float)) else None


# The oldest stored state moves only when a purge runs, so one read serves every page of a
# call, and calls close together, without a query per entity.
OLDEST_STATE_CACHE_SECONDS = 60.0
_OLDEST_STATE_KEY = "phoenix_mcp_recorder_oldest_state"


async def oldest_stored_state(instance: Any, hass: HomeAssistant) -> datetime | None:
    """The Recorder's oldest stored state, or None when it holds none or cannot be read."""
    cached = hass.data.get(_OLDEST_STATE_KEY)
    if isinstance(cached, tuple) and time.monotonic() - cached[0] < OLDEST_STATE_CACHE_SECONDS:
        return cast(datetime | None, cached[1])
    try:
        oldest = await instance.async_add_executor_job(read_oldest_state, hass)
    except Exception:  # the configured retention still answers
        _LOGGER.debug("The Recorder's oldest stored state could not be read", exc_info=True)
        oldest = None
    value = oldest if isinstance(oldest, datetime) else None
    hass.data[_OLDEST_STATE_KEY] = (time.monotonic(), value)
    return value


def read_statistic_issues(hass: HomeAssistant, statistic_id: str) -> list[dict[str, Any]]:
    """Core's statistics validation issues for one statistic. Recorder executor only."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    return [issue.as_dict() for issue in recorder_stats.validate_statistics(hass).get(statistic_id, [])]


def read_all_statistic_issues(hass: HomeAssistant) -> dict[str, list[dict[str, Any]]]:
    """Core's statistics validation issues for every statistic, in one pass. Recorder executor only."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    return {statistic_id: [issue.as_dict() for issue in issues]
            for statistic_id, issues in recorder_stats.validate_statistics(hass).items() if issues}


def count_state_rows(hass: HomeAssistant, since: datetime, limit: int) -> list[tuple[str, int]]:
    """The entities that wrote the most state rows since ``since``, busiest first. Recorder executor only.

    One grouped count over the states table, never a read of the rows themselves.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder.db_schema import States, StatesMeta
    from homeassistant.components.recorder.util import session_scope
    from sqlalchemy import func, select

    query = (
        select(StatesMeta.entity_id, func.count(States.state_id).label("rows"))
        .join(States, States.metadata_id == StatesMeta.metadata_id)
        .where(States.last_updated_ts >= since.timestamp())
        .group_by(StatesMeta.entity_id)
        .order_by(func.count(States.state_id).desc())
        .limit(limit)
    )
    with session_scope(hass=hass, read_only=True) as session:
        return [(str(entity_id), int(rows)) for entity_id, rows in session.execute(query) if entity_id]


def state_rows_by_hour(hass: HomeAssistant, entity_id: str, hours: list[datetime], end: datetime) -> list[int]:
    """How many state rows one entity wrote in each hour starting at ``hours``, the last running to ``end``.
    Recorder executor only.

    One count per hour over the states table's (metadata_id, last_updated_ts) index, never a read of
    the rows: a chatty entity writes tens of thousands a day, and the database counts them in place.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder.db_schema import States, StatesMeta
    from homeassistant.components.recorder.util import session_scope
    from sqlalchemy import func, select

    with session_scope(hass=hass, read_only=True) as session:
        metadata_id = session.execute(
            select(StatesMeta.metadata_id).where(StatesMeta.entity_id == entity_id)).scalar()
        if metadata_id is None:
            return [0] * len(hours)
        counts = []
        for index, start in enumerate(hours):
            stop = hours[index + 1] if index + 1 < len(hours) else end
            counts.append(int(session.execute(
                select(func.count(States.state_id)).where(
                    States.metadata_id == metadata_id, States.last_updated_ts >= start.timestamp(),
                    States.last_updated_ts < stop.timestamp())).scalar() or 0))
        return counts


def count_distinct_states(hass: HomeAssistant, entity_ids: list[str], since: datetime) -> dict[str, int]:
    """How many different states each entity stored since ``since``. Recorder executor only.

    A restart writes the same state again, so a row is no sign of use; a second value is. Unknown
    and unavailable are not values anyone set.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder.db_schema import States, StatesMeta
    from homeassistant.components.recorder.util import session_scope
    from sqlalchemy import func, select

    query = (
        select(StatesMeta.entity_id, func.count(func.distinct(States.state)))
        .join(States, States.metadata_id == StatesMeta.metadata_id)
        .where(StatesMeta.entity_id.in_(entity_ids), States.last_updated_ts >= since.timestamp(),
               States.state.not_in(("unknown", "unavailable")))
        .group_by(StatesMeta.entity_id)
    )
    with session_scope(hass=hass, read_only=True) as session:
        return {str(entity_id): int(count) for entity_id, count in session.execute(query) if entity_id}


def read_events(hass: HomeAssistant, event_types: list[str], since: datetime, limit: int = 200) -> list[dict[str, Any]]:
    """Recorded events of these types since ``since``, newest first, with their data. Recorder executor only."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder.db_schema import EventData, Events, EventTypes
    from homeassistant.components.recorder.util import session_scope
    from sqlalchemy import select

    query = (
        select(EventTypes.event_type, Events.time_fired_ts, EventData.shared_data)
        .join(EventTypes, Events.event_type_id == EventTypes.event_type_id)
        .outerjoin(EventData, Events.data_id == EventData.data_id)
        .where(EventTypes.event_type.in_(event_types), Events.time_fired_ts >= since.timestamp())
        .order_by(Events.time_fired_ts.desc())
        .limit(limit)
    )
    rows: list[dict[str, Any]] = []
    with session_scope(hass=hass, read_only=True) as session:
        for event_type, fired, shared in session.execute(query):
            if fired is None:
                continue
            try:
                payload = json.loads(shared) if shared else {}
            except ValueError:
                payload = {}
            rows.append({"type": str(event_type), "at": datetime.fromtimestamp(float(fired), tz=dt_util.UTC),
                         "data": payload if isinstance(payload, dict) else {}})
    return rows


def read_recorder_runs(hass: HomeAssistant, since: datetime) -> list[dict[str, Any]]:
    """Home Assistant's runs that started since ``since``, oldest first. Recorder executor only.

    Each run is one Home Assistant start; ``crashed`` says the run ended without a clean shutdown,
    which the recorder marks when the next start finds it still open.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder.db_schema import RecorderRuns
    from homeassistant.components.recorder.util import session_scope
    from sqlalchemy import select

    query = select(RecorderRuns.start, RecorderRuns.end, RecorderRuns.closed_incorrect).where(
        RecorderRuns.start >= since).order_by(RecorderRuns.start)
    with session_scope(hass=hass, read_only=True) as session:
        return [{"start": start, "end": end, "crashed": bool(crashed)} for start, end, crashed in session.execute(query)]


async def statistic_issue_warnings(instance: Any, hass: HomeAssistant, statistic_id: str) -> list[str]:
    """One warning naming what Core's statistics check reports for a statistic, or none."""
    try:
        issues = await instance.async_add_executor_job(read_statistic_issues, hass, statistic_id)
    except Exception:  # the warning is advisory
        _LOGGER.debug("Statistics validation failed for %s", statistic_id, exc_info=True)
        return []
    if not isinstance(issues, list):
        return []
    named = []
    for issue in issues:
        if not isinstance(issue, dict) or not isinstance(issue.get("type"), str):
            continue
        data = issue.get("data")
        if not isinstance(data, dict):
            data = {}
        details = ", ".join(f"{key}={value}" for key, value in data.items() if key != "statistic_id")
        named.append(f"{issue['type']} ({details})" if details else issue["type"])
    if not named:
        return []
    return [f"Home Assistant's statistics check reports for this statistic: {'; '.join(named)}."]


def recorder_envelope(
    *,
    entity_id: str,
    window: RecorderWindow,
    covered_start: datetime,
    covered_end: datetime,
    rows: list[dict[str, Any]],
    timestamp_getter: Any,
    effective_limit: int,
    has_more: bool,
    next_cursor: datetime | None,
    retention: dict[str, Any],
    warnings: list[str],
    result_key: Literal["history", "statistics"],
    newest_first: bool = False,
) -> dict[str, Any]:
    """Build the common cursor-based Recorder response contract.

    ``covered_range`` is what this page read and ``data_range`` spans its rows. With
    ``has_more``, ``unread_range`` names the side of the range that no page has read.
    """
    timestamps = [stamp for row in rows if (stamp := timestamp_getter(row)) is not None]
    data_range = None
    if timestamps:
        data_range = {"start": iso_utc(min(timestamps)), "end": iso_utc(max(timestamps))}
    unread: dict[str, Any] = {}
    if has_more:
        start, end = (window.start, covered_start) if newest_first else (covered_end, window.end)
        unread["unread_range"] = {"start": iso_utc(start), "end": iso_utc(end)}
    return {
        "entity_id": entity_id,
        "requested_range": {"start": iso_utc(window.start), "end": iso_utc(window.end)},
        "covered_range": {"start": iso_utc(covered_start), "end": iso_utc(covered_end)},
        **unread,
        "data_range": data_range,
        "count": len(rows),
        "limit": window.limit,
        "effective_limit": effective_limit,
        "has_more": has_more,
        "next_cursor": iso_utc(next_cursor) if next_cursor is not None else None,
        "retention": retention,
        "warnings": warnings,
        result_key: rows,
    }


# Row pages go to the model as one CSV table: keys repeated on every JSON row cost about a third of a
# page's input tokens, and unrounded statistics means cost more.
_ROW_TIME_KEYS = ("when", "start", "last_reset")
_ROW_COLUMN_ORDER = ("when", "start", "state", "mean", "min", "max", "sum", "change", "last_reset")
_RANGE_KEYS = ("requested_range", "covered_range", "unread_range", "data_range")


def local_iso(value: Any, *, seconds: bool) -> Any:
    """An ISO time in Home Assistant's timezone, to the second when asked; other values unchanged."""
    if isinstance(value, str):
        try:
            value = parse_datetime(value) or value
        except ValueError:
            return value
    if not isinstance(value, datetime):
        return value
    local = dt_util.as_local(value)
    return (local.replace(microsecond=0) if seconds else local).isoformat()


def _compact_number(value: Any) -> Any:
    """A float to 4 significant digits, never fewer than 2 decimals; other values unchanged."""
    if not isinstance(value, float) or not math.isfinite(value) or value == 0:
        return value
    return round(value, max(2, 3 - math.floor(math.log10(abs(value)))))


def rows_csv(rows: list[dict[str, Any]]) -> str:
    """Rows as CSV with a header: local times to the second, compact numbers, an empty cell for null.

    end is dropped (the next row's start), and a column that is null in every row is left out. No rows is an empty string.
    """
    if not rows:
        return ""
    columns = [key for key in _ROW_COLUMN_ORDER if any(row.get(key) is not None for row in rows)]
    columns += [key for row in rows for key in row
                if key not in columns and key != "end" and row.get(key) is not None]
    columns = list(dict.fromkeys(columns))
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        cells = []
        for key in columns:
            value = row.get(key)
            value = local_iso(value, seconds=True) if key in _ROW_TIME_KEYS else _compact_number(value)
            cells.append("" if value is None else value)
        writer.writerow(cells)
    return out.getvalue()


def compact_row_page(body: dict[str, Any], result_key: Literal["history", "statistics"]) -> dict[str, Any]:
    """A recorder_envelope page with its rows as <result_key>_csv and its ranges in local time.

    next_cursor keeps its exact UTC value, since it continues the page.
    """
    out = {key: value for key, value in body.items() if key != result_key}
    for key in _RANGE_KEYS:
        if isinstance(out.get(key), dict):
            out[key] = {edge: local_iso(value, seconds=False) for edge, value in out[key].items()}
    out[f"{result_key}_csv"] = rows_csv(body[result_key])
    return out


def floor_statistic_period(value: datetime, period: str) -> datetime:
    """Floor a timestamp to a Home Assistant local calendar period."""
    local = dt_util.as_local(value)
    if period == "5minute":
        local = local.replace(minute=local.minute - local.minute % 5, second=0, microsecond=0)
    elif period == "hour":
        local = local.replace(minute=0, second=0, microsecond=0)
    elif period == "day":
        local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "week":
        local = local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=local.weekday())
    elif period == "month":
        local = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period == "year":
        local = local.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        raise ValueError(f"Unsupported statistics period: {period}")
    return dt_util.as_utc(local)


def add_statistic_periods(value: datetime, period: str, count: int) -> datetime:
    """Advance by local calendar periods without losing DST alignment."""
    if period == "5minute":
        return dt_util.as_utc(value) + timedelta(minutes=5 * count)
    elif period == "hour":
        return dt_util.as_utc(value) + timedelta(hours=count)

    local = dt_util.as_local(value)
    if period == "day":
        result = local + timedelta(days=count)
    elif period == "week":
        result = local + timedelta(weeks=count)
    elif period in ("month", "year"):
        months = count if period == "month" else count * 12
        month_index = local.year * 12 + local.month - 1 + months
        year, zero_month = divmod(month_index, 12)
        month = zero_month + 1
        result = local.replace(year=year, month=month, day=min(local.day, monthrange(year, month)[1]))
    else:
        raise ValueError(f"Unsupported statistics period: {period}")
    return dt_util.as_utc(result)


def ceil_statistic_period(value: datetime, period: str) -> datetime:
    """Ceil a timestamp to the next local calendar bucket boundary."""
    floor = floor_statistic_period(value, period)
    if floor == value:
        return floor
    return add_statistic_periods(floor, period, 1)


def statistic_page(window: RecorderWindow, period: str) -> tuple[datetime, datetime, int, bool]:
    """Return (page_start, page_end, effective_limit, has_more) for an aligned statistics page.

    The page is capped at the period's row limit and never extends past the
    requested end rounded up to a bucket boundary.
    """
    effective_limit = min(window.limit, STATISTIC_PERIOD_LIMITS[period])
    page_start = floor_statistic_period(window.page_start, period)
    requested_end = ceil_statistic_period(window.end, period)
    page_end = min(add_statistic_periods(page_start, period, effective_limit), requested_end)
    return page_start, page_end, effective_limit, page_end < requested_end


def read_statistic_metadata(hass: HomeAssistant, statistic_ids: set[str]) -> dict[str, Any]:
    """Return each statistic's Recorder metadata in one query. Recorder executor only.

    A statistic_id without statistics is absent.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    return {statistic_id: found[1]
            for statistic_id, found in recorder_stats.get_metadata(hass, statistic_ids=statistic_ids).items()}


def read_statistic_values(
    hass: HomeAssistant, start: datetime, end: datetime, statistic_id: str, meta: Any, types: set[Any],
) -> tuple[dict[str, Any], str | None]:
    """Return mean, min, max and change of a statistic over [start, end) given its metadata. Recorder executor only.

    Values are in the display unit, the label. A type the statistic does not keep is absent and
    never asked for, as Core's query would fail.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    kept = {kind for kind in types if (meta.get("has_sum") if kind == "change"
                                       else meta.get("mean_type", meta.get("has_mean")))}
    values = recorder_stats.statistic_during_period(hass, start, end, statistic_id, kept, None) if kept else {}
    unit = recorder_stats.get_display_unit(hass, statistic_id, meta.get("unit_class"), meta.get("unit_of_measurement"))
    return {key: value for key, value in values.items() if value is not None}, unit


def read_statistic_window(
    hass: HomeAssistant, start: datetime, end: datetime, statistic_id: str, types: set[Any],
) -> tuple[dict[str, Any], str | None] | None:
    """Return mean, min, max and change of one statistic over [start, end), None with no statistics.

    Recorder executor only.
    """
    meta = read_statistic_metadata(hass, {statistic_id}).get(statistic_id)
    return None if meta is None else read_statistic_values(hass, start, end, statistic_id, meta, types)


# The first Core release whose statistics reader leaves last_reset out of the unit conversion.
LAST_RESET_UNCONVERTED_SINCE = "2026.11.0"


def _core_converts_last_reset() -> bool:
    """Whether the running Core passes last_reset through the unit converter; an unreadable version counts as yes."""
    try:
        return AwesomeVersion(HA_VERSION) < AwesomeVersion(LAST_RESET_UNCONVERTED_SINCE)
    except Exception:  # the second read is only a cost, a converted timestamp is wrong data
        return True


def read_statistics_page(
    hass: HomeAssistant, start: datetime, end: datetime, statistic_id: str,
    period: Literal["5minute", "day", "hour", "week", "month", "year"], types: set[Any],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None, list[str]]:
    """Read one statistics page with Core's unit label. Recorder executor only.
    Returns (rows, units, warnings); the label comes from metadata, None meaning none exists.
    Before LAST_RESET_UNCONVERTED_SINCE, converted last_reset values are re-read unconverted,
    or omitted when that fails.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    result = recorder_stats.statistics_during_period(hass, start, end, {statistic_id}, period, None, types)
    rows = [dict(row) for row in result.get(statistic_id, [])]
    converts_resets = _core_converts_last_reset()
    try:
        metadata = recorder_stats.get_metadata(hass, statistic_ids={statistic_id}).get(statistic_id)
    except Exception:  # the values stay usable without their label
        _LOGGER.warning("Recorder metadata for %s could not be read", statistic_id, exc_info=True)
        dropped = [row.pop("last_reset", None) for row in rows] if converts_resets else []
        dropped_any = any(value is not None for value in dropped)
        return rows, None, [
            "The unit could not be read from Recorder metadata, so these values are unlabelled."
            + (" last_reset was omitted because it may carry a unit conversion." if dropped_any else "")
        ]
    if metadata is None:
        return rows, None, []
    stored = metadata[1].get("unit_of_measurement")
    unit_class = metadata[1].get("unit_class")
    display = recorder_stats.get_display_unit(hass, statistic_id, unit_class, stored)
    units = {
        "display_unit_of_measurement": display,
        "statistics_unit_of_measurement": stored,
        "unit_class": unit_class,
    }
    if not converts_resets or display == stored or not any(row.get("last_reset") is not None for row in rows):
        return rows, units, []
    # A unitless stored unit is None, which Core's converters accept as a unit.
    same_unit = cast(dict[str, str], {
        converter.UNIT_CLASS: stored for converter in recorder_stats.UNIT_CLASS_TO_UNIT_CONVERTER.values()})
    try:
        reset_rows = recorder_stats.statistics_during_period(
            hass, start, end, {statistic_id}, period, same_unit, {"last_reset"}).get(statistic_id, [])
        resets: dict[Any, Any] = {row["start"]: row.get("last_reset") for row in reset_rows}
    except Exception:  # omit rather than return converted timestamps
        _LOGGER.warning("Unconverted last_reset values for %s could not be read", statistic_id, exc_info=True)
        resets = {}
    omitted = False
    for row in rows:
        if "last_reset" not in row:
            continue
        if row.get("start") in resets:
            row["last_reset"] = resets[row["start"]]
        else:
            omitted |= row.pop("last_reset") is not None
    warnings = ["last_reset was omitted from some rows because its unconverted value could not be read."] if omitted else []
    return rows, units, warnings
