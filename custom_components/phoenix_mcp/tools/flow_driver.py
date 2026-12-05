"""Bounded driver for one Home Assistant data-entry flow, for repair fixes and config subentries.

The caller starts the flow on its own manager and says what success looks like; this module
answers each form from the caller's flat values and each menu from its menu choices, waits a
bounded time on progress steps Home Assistant runs by itself, refuses browser and OAuth steps,
and aborts anything it does not finish. A progress step still running at the deadline is left
running, since closing its flow would stop the integration's task. It never reads or writes
stored configuration itself: Home Assistant's flow validates and applies.

Inspection opens a flow, describes its first step with Home Assistant's own English strings, and
closes it without submitting anything, so an agent can read a form before an approval is asked.
A flow that ends gets the integration's text for its abort reason or its new entry, as Home
Assistant's dialog shows it, falling back to Home Assistant's common abort strings.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
from pathlib import Path
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import voluptuous as vol
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.data_entry_flow import EVENT_DATA_ENTRY_FLOW_PROGRESSED, FlowResultType, UnknownFlow
from homeassistant.helpers.translation import async_get_translations

from ..const import (
    FLOW_OPTION_LABELS_MAX, FLOW_PROGRESS_WAIT_SECONDS, HELPER_FIELD_HELP_MAX, HELPER_STEP_HELP_MAX,
    REDACTION_SENTINEL,
)
from ..helpers import log_fail_open
from ..policy_engine import is_sensitive_key
from ..request_authority import AuthorityChangedError, check_request_authority
from .integration_reconfigure import (
    FLOW_STEP_BUDGET, RECONFIGURE_SUCCESS_REASON, _form_payload, _public_schema, _result_type,
)

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class FlowOutcome:
    """What one bounded flow run did, without guessing past what Home Assistant reported.

    ``running`` is a progress step still running at the deadline: its flow is left open.
    """

    finished: bool
    submitted: bool
    reason: str
    result: Mapping[str, Any] | None = None
    details: dict[str, Any] = field(default_factory=dict)
    running: bool = False


# Steps that need a browser: an external sign-in page or OAuth.
_BROWSER_TYPES = frozenset({FlowResultType.EXTERNAL_STEP, FlowResultType.EXTERNAL_STEP_DONE})
_PROGRESS_TYPES = frozenset({FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE})
BROWSER_STEP_REASON = "Browser and OAuth steps are unsupported; finish this in Home Assistant's frontend."
# How often a progress wait also reads the flow's current step, for a flow whose change
# arrived before the wait listened for it.
_PROGRESS_POLL_SECONDS = 2.0


def _abort(manager: Any, flow_id: str | None) -> None:
    if not flow_id:
        return
    try:
        manager.async_abort(flow_id)
    except Exception:  # already finished or gone is harmless
        _LOGGER.debug("Could not abort flow %s", flow_id, exc_info=True)


# Home Assistant's next_flow types (FlowType in config_entries), by value.
_CONFIG_FLOW, _OPTIONS_FLOW, _SUBENTRY_FLOW = "config_flow", "options_flow", "config_subentries_flow"
_FOLLOW_UP_NOTE = (
    "Home Assistant opened this flow when the previous one finished, often to finish the setup. "
    "Phoenix closed it; call continue_with to run it under its own checks and approval."
)


def follow_up_flow(hass: HomeAssistant, result: Mapping[str, Any]) -> dict[str, Any] | None:
    """The flow Home Assistant opened after this one finished (next_flow), closed, and how to run it.

    No Phoenix tool joins a flow by its id, so the open flow is aborted, and the reply names the
    tool and arguments that start the same flow again under that tool's own capability, scope and
    approval checks. None when the result names no follow-up flow.
    """
    next_flow = result.get("next_flow")
    if not isinstance(next_flow, (list, tuple)) or len(next_flow) != 2:
        return None
    flow_type, flow_id = str(getattr(next_flow[0], "value", next_flow[0])), next_flow[1]
    managers: dict[str, Any] = {_CONFIG_FLOW: hass.config_entries.flow, _OPTIONS_FLOW: hass.config_entries.options,
                _SUBENTRY_FLOW: hass.config_entries.subentries}
    manager = managers.get(flow_type)
    handler: Any = None
    if manager is not None:
        try:
            handler = manager.async_get(flow_id).get("handler")
        except Exception:  # already finished or gone: nothing left to close
            handler = None
        _abort(manager, flow_id)
    if flow_type == _SUBENTRY_FLOW and isinstance(handler, tuple) and len(handler) == 2:
        entry_id, subentry_type = handler
        return {"type": "subentry", "subentry_type": subentry_type, "note": _FOLLOW_UP_NOTE,
                "continue_with": {"tool": "set_integration_subentry",
                                  "arguments": {"entry_id": entry_id, "subentry_type": subentry_type}}}
    if flow_type == _OPTIONS_FLOW and isinstance(handler, str):
        return {"type": "options", "note": _FOLLOW_UP_NOTE + " Read get_helper_settings first.",
                "continue_with": {"tool": "set_helper_settings", "arguments": {"entry_id": handler}}}
    return {"type": flow_type, **({"domain": handler} if isinstance(handler, str) else {}),
            "note": ("Home Assistant opened another setup flow, which Phoenix closed. No Phoenix tool "
                     "runs it: finish it in Home Assistant under Settings > Devices & services.")}


async def _progress_changed(manager: Any, flow_id: str, step_id: Any, deadline: float) -> bool:
    """Wait for Home Assistant to report the flow's progress step changed; False at the deadline.

    Home Assistant fires its progressed event when the step's task ends or its text changes; the
    flow's current step is also read every few seconds, and a flow that is gone has changed too.
    """
    loop = asyncio.get_running_loop()
    changed = asyncio.Event()
    hass = getattr(manager, "hass", None)

    @callback
    def progressed(event: Event) -> None:
        if event.data.get("flow_id") == flow_id:
            changed.set()

    unsubscribe = hass.bus.async_listen(EVENT_DATA_ENTRY_FLOW_PROGRESSED, progressed) if hass is not None else None
    try:
        while not changed.is_set():
            try:
                if manager.async_get(flow_id).get("step_id") != step_id:
                    return True
            except UnknownFlow:
                return True
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False
            try:
                await asyncio.wait_for(changed.wait(), min(remaining, _PROGRESS_POLL_SECONDS))
            except TimeoutError:
                continue
        return True
    finally:
        if unsubscribe is not None:
            unsubscribe()


async def _through_progress(
    manager: Any, flow_id: Any, result: Mapping[str, Any], deadline: float,
) -> Mapping[str, Any] | FlowOutcome | None:
    """The flow's first step after its progress steps, an outcome when it ended, or None at the deadline.

    Authority is checked again after each wait, before the flow is asked for its next step.
    """
    while _result_type(result) in _PROGRESS_TYPES:
        if _result_type(result) is FlowResultType.SHOW_PROGRESS and not await _progress_changed(
                manager, flow_id, result.get("step_id"), deadline):
            return None
        check_request_authority()
        try:
            result = await manager.async_configure(flow_id)
        except UnknownFlow:
            return FlowOutcome(False, True, "The flow ended while Home Assistant ran its progress step.",
                               details={"step_id": result.get("step_id")})
    return result


async def async_drive_flow(
    manager: Any,
    start: Callable[[], Awaitable[Mapping[str, Any]]],
    config: Mapping[str, Any],
    menu_choices: list[str],
    success: Callable[[Mapping[str, Any]], bool],
) -> FlowOutcome:
    """Run a flow from ``start`` to a result ``success`` accepts, answering from the caller's values.

    ``submitted`` says whether any answer reached the integration, so a failure after it may
    have changed something. Unused values are reported, not ignored silently.
    """
    try:
        result = await start()
    except Exception as err:  # integration import or init failure
        return FlowOutcome(False, False, "The flow could not be started.", details={"error": type(err).__name__})
    flow_id = result.get("flow_id")
    encountered: set[str] = set()
    menu_index = 0
    submitted = False
    deadline = asyncio.get_running_loop().time() + FLOW_PROGRESS_WAIT_SECONDS
    try:
        for _step in range(FLOW_STEP_BUDGET):
            kind = _result_type(result)
            if kind in _PROGRESS_TYPES:
                # Home Assistant runs this step by itself, often after earlier answers were sent.
                submitted = True
                after = await _through_progress(manager, flow_id, result, deadline)
                if after is None:
                    return FlowOutcome(False, True, (
                        "Home Assistant is still running this step. Phoenix left it running, since closing the "
                        "flow would stop it; check the result later before trying again."), running=True,
                        details={"step_id": result.get("step_id"), "progress_action": result.get("progress_action"),
                                 "waited_seconds": FLOW_PROGRESS_WAIT_SECONDS})
                if isinstance(after, FlowOutcome):
                    return after
                result = after
                kind = _result_type(result)
            if kind is FlowResultType.FORM:
                if submitted and result.get("errors"):
                    _abort(manager, flow_id)
                    return FlowOutcome(False, True, "The integration rejected the submitted values.", details={
                        "validation_errors": result.get("errors") or {}, "schema": _public_schema(result),
                        "step_id": result.get("step_id")})
                payload, missing = _form_payload(result, config, encountered)
                if payload is None or missing:
                    _abort(manager, flow_id)
                    return FlowOutcome(False, submitted, missing[0] if payload is None else "Required values are missing from config.",
                                       details={"missing_fields": missing, "schema": _public_schema(result),
                                                "step_id": result.get("step_id")})
                submitted = True
                try:
                    result = await manager.async_configure(flow_id, payload)
                except vol.Invalid as err:
                    _abort(manager, flow_id)
                    return FlowOutcome(False, True, "The integration rejected the submitted values.",
                                       details={"validation_error": str(err), "step_id": result.get("step_id")})
                continue
            if kind is FlowResultType.MENU:
                raw = result.get("menu_options")
                options = list(raw) if isinstance(raw, (list, tuple)) else list(raw or {})
                if menu_index >= len(menu_choices) or (options and menu_choices[menu_index] not in options):
                    _abort(manager, flow_id)
                    return FlowOutcome(False, submitted, "The flow needs a menu choice it offers.", details={
                        "step_id": result.get("step_id"), "menu_options": options, "menu_choice_index": menu_index})
                choice = menu_choices[menu_index]
                menu_index += 1
                submitted = True
                result = await manager.async_configure(flow_id, {"next_step_id": choice})
                continue
            if kind in _BROWSER_TYPES:
                _abort(manager, flow_id)
                return FlowOutcome(False, submitted, BROWSER_STEP_REASON,
                                   details={"step_type": getattr(kind, "value", kind)})
            if success(result):
                details: dict[str, Any] = {"unused_config_fields": sorted(set(config) - encountered),
                                           "unused_menu_choices": menu_choices[menu_index:]}
                hass = getattr(manager, "hass", None)
                if hass is not None and (follow_up := follow_up_flow(hass, result)) is not None:
                    details["next_flow"] = follow_up
                return FlowOutcome(True, submitted, "Home Assistant accepted the flow.", result, details)
            _abort(manager, flow_id)
            return FlowOutcome(False, submitted, "The integration ended the flow without the expected result.", result, {
                "flow_result_type": getattr(kind, "value", kind), "flow_reason": result.get("reason")})
        _abort(manager, flow_id)
        return FlowOutcome(False, submitted, "The flow exceeded Phoenix's step budget.", details={"step_budget": FLOW_STEP_BUDGET})
    except AuthorityChangedError:
        _abort(manager, flow_id)
        raise
    except Exception as err:  # third-party flow boundary; keep the ambiguity visible
        _LOGGER.exception("Flow %s failed", flow_id)
        _abort(manager, flow_id)
        return FlowOutcome(False, submitted, "The flow failed inside the integration.", details={"error": type(err).__name__})


def inspect_mode(args: Mapping[str, Any]) -> tuple[bool, str | None]:
    """Whether a flow tool was asked only to show its first step, or why the request is malformed."""
    value = args.get("inspect", False)
    if not isinstance(value, bool):
        return False, "inspect must be true or false."
    if value and (args.get("config") or args.get("menu_choices")):
        return True, "inspect shows the first step without submitting anything, so it takes no config or menu_choices."
    return value, None


_PLACEHOLDER = re.compile(r"\{([A-Za-z0-9_]+)\}")
# A stored value shorter than this is not looked for inside a longer placeholder, or every number
# and short word in the entry would hide unrelated text.
_STORED_SUBSTRING_MIN = 4


def fill_placeholders(text: str, placeholders: Mapping[str, Any]) -> str:
    """``text`` with each ``{name}`` the step supplies filled in; unknown names stay as written."""
    return _PLACEHOLDER.sub(
        lambda match: str(placeholders[match.group(1)]) if match.group(1) in placeholders else match.group(0), text)


def translated_errors(strings: Mapping[str, str], base: str, errors: Any, placeholders: Mapping[str, Any]) -> dict[str, str]:
    """Home Assistant's English text for each form error code; a code without text stays a code."""
    out: dict[str, str] = {}
    for name, code in (errors.items() if isinstance(errors, Mapping) else ()):
        text = strings.get(f"{base}error.{code}") if isinstance(code, str) else None
        out[str(name)] = (fill_placeholders(text.strip(), placeholders)[:HELPER_FIELD_HELP_MAX]
                          if isinstance(text, str) and text.strip() else str(code))
    return out


# Where the common abort texts sit among a flow's strings: no integration key starts so.
_COMMON_ABORT = "common.config_flow.abort."
_common_abort_cache: dict[str, str] | None = None


def _read_common_abort_strings() -> dict[str, str]:
    """Home Assistant's common abort texts from its strings file; empty when it cannot be read."""
    try:
        # The strings file sits beside Core's own core.py.
        core_file = sys.modules[HomeAssistant.__module__].__file__ or ""
        source = json.loads((Path(core_file).parent / "strings.json").read_text(encoding="utf-8"))
        table = source["common"]["config_flow"]["abort"]
    except Exception as exc:  # the texts are documentation, never required
        log_fail_open(_LOGGER, "Home Assistant's common flow abort strings could not be read", exc)
        return {}
    return {f"{_COMMON_ABORT}{key}": value for key, value in table.items()
            if isinstance(key, str) and isinstance(value, str)}


async def _common_abort_strings(hass: HomeAssistant) -> dict[str, str]:
    global _common_abort_cache
    if _common_abort_cache is None:
        _common_abort_cache = await hass.async_add_executor_job(_read_common_abort_strings)
    return _common_abort_cache


async def async_flow_strings(hass: HomeAssistant, domain: str, category: str) -> dict[str, str]:
    """The integration's English strings for one category, its selector option labels and
    Home Assistant's common abort texts; empty parts are left out."""
    strings: dict[str, str] = dict(await _common_abort_strings(hass))
    for wanted in (category, "selector"):
        try:
            strings.update(await async_get_translations(hass, "en", wanted, [domain]))
        except Exception as exc:  # strings are documentation, never required
            log_fail_open(_LOGGER, "an integration's flow text could not be read", exc)
    return strings


def ending_text(result: Mapping[str, Any], strings: Mapping[str, str], base: str,
                placeholders: Mapping[str, Any]) -> str | None:
    """Home Assistant's text for how a flow ended: its abort reason or its new entry; else None.

    An abort reads ``<base>abort.<reason>``, then the common abort text of that reason; a created
    entry reads ``<base>create_entry.<description>``, ``default`` when it names none.
    """
    kind = _result_type(result)
    if kind is FlowResultType.ABORT and isinstance(reason := result.get("reason"), str):
        text = strings.get(f"{base}abort.{reason}") or strings.get(f"{_COMMON_ABORT}{reason}")
    elif kind is FlowResultType.CREATE_ENTRY:
        key = result.get("description") or "default"
        text = strings.get(f"{base}create_entry.{key}") if isinstance(key, str) else None
    else:
        return None
    return fill_placeholders(text.strip(), placeholders)[:HELPER_STEP_HELP_MAX] if isinstance(text, str) and text.strip() else None


async def async_ending_text(
    hass: HomeAssistant, result: Mapping[str, Any] | None, domain: str, category: str, base: str,
    stored: set[str], scrub: Callable[[str], Any],
) -> str | None:
    """ending_text for a flow that ended, with its placeholders made safe for the key."""
    if not isinstance(result, Mapping) or _result_type(result) not in (FlowResultType.ABORT, FlowResultType.CREATE_ENTRY):
        return None
    strings = await async_flow_strings(hass, domain, category)
    return ending_text(result, strings, base, safe_placeholders(result.get("description_placeholders"), stored, scrub))


def stored_strings(values: Iterable[Any]) -> set[str]:
    """Every scalar inside stored configuration, as text, to keep it out of what a step shows."""
    found: set[str] = set()

    def walk(value: Any, depth: int) -> None:
        if depth > 8:
            return
        if isinstance(value, Mapping):
            for item in value.values():
                walk(item, depth + 1)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                walk(item, depth + 1)
        elif isinstance(value, (str, int, float)) and not isinstance(value, bool):
            text = str(value).strip()
            if text:
                found.add(text)

    for value in values:
        walk(value, 0)
    return found


def safe_placeholders(
    placeholders: Any, stored: set[str], scrub: Callable[[str], Any],
) -> dict[str, str]:
    """A step's placeholders as an agent may read them.

    A flow often fills a placeholder from the entry's own configuration (a host, a URL), which
    Phoenix never shows, so a value matching or containing a stored value is withheld, as is any
    value under a sensitive name. The rest is scrubbed for the key.
    """
    out: dict[str, str] = {}
    for name, value in (placeholders.items() if isinstance(placeholders, Mapping) else ()):
        text = str(value)
        if (is_sensitive_key(str(name)) or text.strip() in stored
                or any(len(item) >= _STORED_SUBSTRING_MIN and item in text for item in stored)):
            out[str(name)] = REDACTION_SENTINEL
        else:
            out[str(name)] = str(scrub(text))
    return out


def option_labels(item: Mapping[str, Any], strings: Mapping[str, str], base: str) -> dict[str, str]:
    """A select field's option labels from the integration's ``selector.<translation_key>`` strings.

    ``base`` is the flow's strings prefix, which names the integration. Empty when the selector
    names no translation key or the integration has no labels for it.
    """
    selector = item.get("selector")
    select = selector.get("select") if isinstance(selector, Mapping) else None
    key = select.get("translation_key") if isinstance(select, Mapping) else None
    parts = base.split(".")
    if not isinstance(key, str) or not isinstance(select, Mapping) or len(parts) < 2 \
            or not isinstance(options := select.get("options"), list):
        return {}
    labels: dict[str, str] = {}
    for option in options[:FLOW_OPTION_LABELS_MAX]:
        value = option.get("value") if isinstance(option, Mapping) else option
        text = strings.get(f"component.{parts[1]}.selector.{key}.options.{value}") if isinstance(value, str) else None
        if isinstance(value, str) and isinstance(text, str) and text.strip():
            labels[value] = text.strip()[:HELPER_FIELD_HELP_MAX]
    return labels


def _annotate(fields: list, strings: Mapping[str, str], base: str, step: str, prefix: str,
              fill: Callable[[str], str]) -> None:
    """Give each field its label, help and option labels from the step's strings; section fields
    read sections.<name>."""
    for item in fields:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        name = item["name"]
        for key, attr in (("data", "label"), ("data_description", "help")):
            text = strings.get(f"{prefix}{key}.{name}")
            if isinstance(text, str) and text.strip():
                item[attr] = fill(text.strip())[:HELPER_FIELD_HELP_MAX]
        if labels := option_labels(item, strings, base):
            item["option_labels"] = labels
        if isinstance(item.get("schema"), list):
            title = strings.get(f"{step}sections.{name}.name")
            if "label" not in item and isinstance(title, str) and title.strip():
                item["label"] = fill(title.strip())[:HELPER_FIELD_HELP_MAX]
            _annotate(item["schema"], strings, base, step, f"{step}sections.{name}.", fill)


def describe_step(result: Mapping[str, Any], strings: Mapping[str, str], base: str,
                  placeholders: Mapping[str, str]) -> dict[str, Any]:
    """One flow step as an agent reads it: its form or menu with Home Assistant's own labels.

    ``base`` is where the flow's strings start (``component.<domain>.config.``); a form keeps no
    stored suggested or default value.
    """
    kind = _result_type(result)
    step_id = result.get("step_id")
    step = f"{base}step.{step_id}." if isinstance(step_id, str) else None

    def fill(text: str) -> str:
        return fill_placeholders(text, placeholders)

    def text(key: str, max_chars: int) -> str | None:
        value = strings.get(f"{step}{key}") if step else None
        return fill(value.strip())[:max_chars] if isinstance(value, str) and value.strip() else None

    body: dict[str, Any] = {"step_id": step_id, "step_type": getattr(kind, "value", kind)}
    for key in ("title", "description"):
        if (value := text(key, HELPER_STEP_HELP_MAX)) is not None:
            body[key] = value
    if kind is FlowResultType.FORM:
        schema = _public_schema(result)
        if schema is None:
            body["schema"] = None
            body["note"] = "This form could not be described; Home Assistant's frontend shows it."
        else:
            if step:
                _annotate(schema, strings, base, step, step, fill)
            body["schema"] = schema
        body["last_step"] = result.get("last_step")
        if (submit := text("submit", HELPER_FIELD_HELP_MAX)) is not None:
            body["submit_label"] = submit
        if result.get("errors"):
            body["errors"] = translated_errors(strings, base, result.get("errors"), placeholders)
    elif kind is FlowResultType.SHOW_PROGRESS:
        action = result.get("progress_action")
        body["progress_action"] = action
        progress = strings.get(f"{base}progress.{action}") if isinstance(action, str) else None
        if isinstance(progress, str) and progress.strip():
            body["progress"] = fill(progress.strip())[:HELPER_STEP_HELP_MAX]
    elif kind is FlowResultType.MENU:
        raw = result.get("menu_options")
        options = list(raw) if isinstance(raw, (list, tuple)) else list(raw or {})
        labels = raw if isinstance(raw, Mapping) else {}
        body["menu_options"] = [
            {"option": option, **({"label": label} if (label := text(f"menu_options.{option}", HELPER_FIELD_HELP_MAX)
                                                        or labels.get(option)) else {})}
            for option in options if isinstance(option, str)
        ]
    return body


async def async_inspect_flow(
    manager: Any,
    start: Callable[[], Awaitable[Mapping[str, Any]]],
    strings: Mapping[str, str],
    base: str,
    stored: set[str],
    scrub: Callable[[str], Any],
) -> dict[str, Any]:
    """Open a flow, describe its first step, and close it; nothing is ever submitted.

    Opening a flow runs the integration's first step, as Home Assistant's own dialog does. A step
    that finishes the flow by itself has run integration code, which the result says rather than
    hide; any other open flow is aborted before returning.
    """
    try:
        result = await start()
    except Exception as err:  # integration import or init failure
        return {"status": "not_started", "reason": "The flow could not be started.", "error": type(err).__name__}
    flow_id = result.get("flow_id")
    kind = _result_type(result)
    try:
        placeholders = safe_placeholders(result.get("description_placeholders"), stored, scrub)
        if kind in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT):
            reason = result.get("reason")
            ended = {
                "status": "flow_ended_at_first_step",
                "step_type": getattr(kind, "value", kind),
                "flow_reason": scrub(str(reason)) if reason is not None else None,
                "may_have_changed": kind is FlowResultType.CREATE_ENTRY or reason == RECONFIGURE_SUCCESS_REASON,
                "reason": "The integration ended its flow without showing a form. Phoenix submitted nothing.",
            }
            if (flow_text := ending_text(result, strings, base, placeholders)) is not None:
                ended["flow_text"] = flow_text
            return ended
        body = {"status": "inspected", "step": describe_step(result, strings, base, placeholders)}
        if kind in _BROWSER_TYPES:
            body["reason"] = BROWSER_STEP_REASON
        elif kind in _PROGRESS_TYPES:
            body["reason"] = (f"Home Assistant runs this step by itself. Without inspect, Phoenix waits up to "
                              f"{FLOW_PROGRESS_WAIT_SECONDS} seconds for it, then continues the flow.")
        return body
    finally:
        if kind not in (FlowResultType.CREATE_ENTRY, FlowResultType.ABORT):
            _abort(manager, flow_id)
