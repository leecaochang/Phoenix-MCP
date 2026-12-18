"""Service calls, with their capability, entity, guardrail and target checks."""

from __future__ import annotations

import asyncio
import html
import re
import json
import logging
from collections.abc import Iterable
from typing import Any
import voluptuous as vol

from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import (
    HomeAssistantError, ServiceNotFound, ServiceNotSupported, ServiceValidationError, Unauthorized,
)

from ..access_key_store import AccessKeyRecord
from ..approval_targets import reviewed_targets, target_binding, TARGETS_CHANGED, targets_current
from ..audit import Outcome
from ..const import (
    CAP_CONFIRM, CAP_DENY, DUAL_GATE_SERVICES, HIGH_RISK_DOMAINS, MUSIC_ASSISTANT_LIBRARY_SERVICES,
    NO_TARGET_SERVICES, PRIMARY_ENTITY_DOMAINS, PROXY_TIMEOUT_SECONDS,
    SERVICE_RESULT_STATES_MAX, APPROVAL_TARGETS_KEY,
    TTS_SPEAK_PLAYER_FIELD, TTS_SPEAK_SERVICE, UPDATE_INSTALL_SERVICE,
    UPDATE_MESSAGE_MAX_CHARS, UPDATE_MESSAGES_MAX_ENTITIES, UPDATE_MESSAGES_SECONDS, UPDATE_NOTES_MAX_CHARS,
)
from ..data import PhoenixData
from .detached_call import async_call_action, CallStillRunning, STILL_RUNNING
from . import media_streams
from ..helpers import (
    service_not_found_hint as _service_not_found_hint, validation_error_message as _validation_error_message,
)
from ..helpers import log_fail_open
from ..tool_input import sanitize_service_data as _sanitize_service_data, str_arg
from ..web_links import web_link
from ..catalog_text import diff_summary_fields as _summary
from ..capability import effective_cap
from ..household_authority import household_service_kwargs
from ..rules_gate import (
    async_apply_rules_to_call, fire_rule_blocked_event, report_refused_entities, stored_body, web_address_review,
)
from ..policy_engine import (
    call_needs_physical_gate, esphome_entry_entities, esphome_entry_refusal, filter_service_response, group_member_ids,
    music_assistant_readable_entries, Permission, required_service_cap, resolve, resolve_read,
    resolve_esphome_user_service, resolve_service_targets, service_target_binding_valid, service_targets_only_rules_refuse,
    unreadable_group_targets, unregistered_targets,
)
from ..request_authority import check_request_authority, mark_dispatch_started, RequestAuthority, write_boundary
from ..routing.plan_currency import service_plan_is_current, bind_service_plan
from ..routing.command_verification import async_verify_command_state
from ..routing.routing_tables import COMMAND_ROUTING_PLAN_KEY
from ..service_targets import (
    call_reach, CallReach, dedicated_tool_refusal, entity_id_argument, gate_entity_ids, merge_speech_players,
    named_script_refusal, script_input_entities, script_input_selector_error, script_input_selectors, secondary_target_error,
    speech_engines, speech_players, speech_target_refusal, template_fields, template_fields_error,
    todo_removal_review, unbound_service_targets, unbound_target_error, unreadable_group_error,
    unregistered_target_error,
    unsupported_secondary_targets,
)
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE, _gate, _rule_confirm_annotation, _pending_or_inline, _tool_error, _tool_refused_before_write, _tool_success, RULE_DENIED_MESSAGE,
    _failure_text, _service_failure, redaction_sentinel_path,
)
from ..redaction import redact_diagnostics, redact_secrets_in_text
from ..web_addresses import home_hosts, outside_hosts
from ..ws_dispatch import WsDispatchError, async_ws_command
from ..request_authority import AuthorityChangedError, _approved_exec_ctx
from ..tool_contracts import normalize_tool_args, service_name_error
from .media_listing import media_listing_response
from .camera import media_read_refusal, remember_generated_image
from .esphome import _ESPHOME_DOMAIN
from .host_files import host_file_refusal
from .system import _execute_restart_ha


_LOGGER = logging.getLogger(__name__)


TODO_PLACEHOLDER_REFUSAL = "Redacted item text cannot be written back. Send the whole new text, or leave the field out to keep it."


async def _tool_call_service(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
    *,
    approve_as: tuple[str, dict] | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: call a HA service with entity targets filtered to WRITE-permitted entities.

    ``approve_as`` names the (tool, saved arguments) a bounded tool's guardrail approval runs as.
    """
    args, error = normalize_tool_args("call_service", args)
    if error:
        # Diagnostics must not override a capability denial. Inspect only the
        # recognized service/selector shape; never repair an unknown selector.
        service_arg = args.get("service")
        domain = str_arg(service_arg.get("domain")) if isinstance(service_arg, dict) else str_arg(args.get("domain"))
        service = str_arg(service_arg.get("name")) if isinstance(service_arg, dict) else str_arg(service_arg)
        dedicated = dedicated_tool_refusal(domain, service)
        cap = dedicated[0] if dedicated is not None else _service_required_cap(args, domain, service, access_key, hass)
        if cap is not None and effective_cap(access_key, cap) == CAP_DENY:
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "call_service"
        return _tool_error(error), "invalid_request", "call_service"
    # Coerced before anything gates on them: service_key and the physical-gate
    # domain check are set-membership tests, so a list-valued domain raises
    # instead of being refused.
    domain = str_arg(args.get("domain"))
    service = str_arg(args.get("service"))
    if not domain or not service:
        return _tool_error("Missing required arguments: domain and service"), "invalid_request", "call_service"

    try:
        household_service_kwargs(hass, domain, service)
    except Unauthorized:
        return _tool_error("Forbidden."), "denied", "call_service"

    if (dedicated := dedicated_tool_refusal(domain, service)) is not None:
        if dedicated[0] and effective_cap(access_key, dedicated[0]) == CAP_DENY:
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "call_service"
        return _tool_error(dedicated[1]), "invalid_request", "call_service"

    service_key = f"{domain}/{service}"
    args, speech_error = merge_speech_players(args, domain, service)
    if speech_error:
        return _tool_error(speech_error), "invalid_request", "call_service"
    secondary_targets = await unsupported_secondary_targets(
        hass, args.get("service_data"), domain=domain, service=service
    )
    if secondary_targets:
        return (
            _tool_error(secondary_target_error(secondary_targets)),
            "invalid_request",
            "call_service",
        )
    if templated := template_fields(args.get("service_data")):
        return _tool_error(template_fields_error(templated)), "invalid_request", "call_service"
    # Item text read through get_todo_items may hold placeholders; set_todo_item refuses them too.
    if domain == "todo" and service in ("add_item", "update_item") and redaction_sentinel_path(args.get("service_data")) is not None:
        return _tool_refused_before_write(TODO_PLACEHOLDER_REFUSAL), "invalid_request", "call_service"
    if refusal := await named_script_refusal(hass, domain, service):
        return _tool_refused_before_write(refusal), "invalid_request", "call_service"
    if media := media_read_refusal(domain, args.get("service_data"), access_key, hass, data):
        return _tool_refused_before_write(media[0]), media[1], "call_service"


    targetless = (service_key in DUAL_GATE_SERVICES | NO_TARGET_SERVICES | MUSIC_ASSISTANT_LIBRARY_SERVICES
                  or domain == _ESPHOME_DOMAIN)
    if not targetless and not any((args.get("entity_id"), args.get("device_id"), args.get("area_id"))):
        if (call_needs_physical_gate(domain=domain, service=service, access_key=access_key, hass=hass)
                and effective_cap(access_key, "cap_physical_control") == CAP_DENY):
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "call_service"
        return (
            _tool_error("An explicit entity_id, device_id, or area_id target is required for an entity service. Targetless services outside the supported allowlist are unavailable through call_service."),
            "invalid_request", "call_service",
        )

    targets: list[str] = []
    reach = CallReach([])
    # A device action reaches everything on its device: an approval binds and shows all of it.
    esphome_device = resolve_esphome_user_service(hass, service) if domain == _ESPHOME_DOMAIN else None
    if esphome_device is not None:
        reach = CallReach(esphome_entry_entities(hass, esphome_device))
    if not targetless:
        targets, _ = resolve_service_targets(
            entity_id=args.get("entity_id"), device_id=args.get("device_id"),
            area_id=args.get("area_id"), service_domain=domain, access_key=access_key, hass=hass,
        )
        # Read from the scripts the call runs, which a device or area target names too.
        if selecting := await script_input_selectors(hass, domain, service, args.get("service_data"), targets):
            return _tool_refused_before_write(script_input_selector_error(selecting)), "invalid_request", "call_service"
        if unbound := await unbound_service_targets(hass, targets, domain=domain, service=service):
            return _tool_refused_before_write(unbound_target_error(domain, service, unbound)), "denied", "call_service"
        if refusal := speech_target_refusal(domain, service, args.get("entity_id"), targets):
            _report_refused_targets(args, access_key, hass)
            return _tool_refused_before_write(refusal), "denied", "call_service"
        reach = call_reach(domain, service, args.get("service_data"), targets, access_key, hass)
        if file := await host_file_refusal(domain, service, args.get("service_data"), targets, access_key, hass):
            return _tool_refused_before_write(file[0]), file[1], "call_service"

    bound_args = bind_service_plan(args, hass, data, access_key)
    if bound_args is None:
        return _tool_error("Command targets or configuration changed."), "denied", "call_service"
    args = bound_args

    required_cap = _service_required_cap(args, domain, service, access_key, hass)
    denied = required_cap is not None and effective_cap(access_key, required_cap) == CAP_DENY
    if reach.refusal and not denied:
        _report_refused_targets(args, access_key, hass, reach.entities)
        return _tool_refused_before_write(reach.refusal), "denied", "call_service"
    if esphome_device is not None and not denied and (
            refusal := esphome_entry_refusal(hass, esphome_device, access_key, service)):
        report_refused_entities(hass, access_key, reach.entities)
        return _tool_refused_before_write(refusal), "denied", "call_service"
    if not targetless and not targets and not denied and (
            unregistered := unregistered_targets(args.get("entity_id"), access_key, hass)):
        return _tool_refused_before_write(unregistered_target_error(unregistered)), "denied", "call_service"
    if required_cap is not None:
        # An approval must bind everything it will reach, and a key holding no target
        # queues nothing. A denied capability refuses without resolving.
        bind_targets = (not targetless or esphome_device is not None) and not denied
        if bind_targets and not (targets or esphome_device is not None):
            _report_refused_targets(args, access_key, hass)
            return _tool_error(_no_target_refusal(args, access_key, hass)), "denied", "call_service"
        # An update replaces running code, and a web address outside the home can carry home data
        # out, so a person reviews either whatever the mode.
        hosts = outside_hosts(args.get("service_data"), home_hosts(hass))
        review = service_key == UPDATE_INSTALL_SERVICE or bool(hosts)
        # An approval that cannot verify its targets at execution could never run.
        bound = reach.entities
        if bind_targets and (review or effective_cap(access_key, required_cap) == CAP_CONFIRM):
            # What a started script's steps reach is judged when the approval runs, so it is bound too.
            bound = list(dict.fromkeys([*bound, *(await stored_body(hass, domain, service, targets)).entities]))
        if (bind_targets and (review or effective_cap(access_key, required_cap) == CAP_CONFIRM)
                and target_binding(bound, hass)["fingerprint"] is None):
            groups = [target for target in targets if group_member_ids(target, hass)]
            refusal = unreadable_group_error(groups) if groups else "Forbidden."
            return _tool_refused_before_write(refusal), "denied", "call_service"
        blocked = await _gate(
            required_cap, access_key, hass, data,
            tool_name="call_service", args=args, request_id=request_id,
            client_ip=client_ip,
            diff=(lambda: _build_diff_with_update_messages(args, access_key, hass, reach.entities, hosts))
            if service_key == UPDATE_INSTALL_SERVICE else (lambda: _build_diff_call_service(args, access_key, hass, hosts)),
            target_entities=bound if bind_targets else None, review=review,
        )
        if blocked is not None:
            if bind_targets and esphome_device is None:
                _report_refused_targets(args, access_key, hass)
            return blocked
    return await _execute_call_service(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip, approve_as=approve_as,
    )


def _report_refused_targets(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, also: Iterable[str] = (),
) -> None:
    """Tell the owner which targets, or entities named in a script's inputs, a guardrail alone kept from this call.

    An approved run reports only what it was reviewed with; the rest was reported when it was requested.
    """
    domain, service = str_arg(args.get("domain")), str_arg(args.get("service"))
    refused = [
        *service_targets_only_rules_refuse(
            entity_id=args.get("entity_id"), device_id=args.get("device_id"), area_id=args.get("area_id"),
            service_domain=domain, access_key=access_key, hass=hass),
        *script_input_entities(domain, service, args.get("service_data"), hass), *also,
    ]
    if _approved_exec_ctx.get():
        refused = reviewed_targets(args, refused)
    report_refused_entities(hass, access_key, refused)


def _no_target_refusal(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> str:
    """The refusal of a call left with no writable target.

    When it named entities alone and this key can read none of them, it answers as describe_entity
    does, so a hidden entity reads as one that does not exist; an entity the key can read but not
    change, or a device or area target, stays Forbidden.
    """
    named = args.get("entity_id")
    ids = [named] if isinstance(named, str) else named if isinstance(named, list) else []
    if (args.get("device_id") or args.get("area_id") or not ids
            or not all(isinstance(item, str) and item and item != "all" for item in ids)):
        return "Forbidden."
    readable = (resolve_read(item, access_key, hass, registry=True) in (Permission.READ, Permission.WRITE)
                for item in ids)
    return "Forbidden." if any(readable) else "Entity not found."


def _play_by_name_hint(domain: str, service: str, call_data: Any) -> str | None:
    """Point a failed media_player.play_media given a name, not an ID or URL, to the tool that searches."""
    if (domain, service) != ("media_player", "play_media") or not isinstance(call_data, dict):
        return None
    content_id = call_data.get("media_content_id", call_data.get("media_id"))
    if not isinstance(content_id, str) or "://" in content_id:
        return None
    return ("A player may not know a name as a media ID. To play something by name, a radio station "
            "included, call media_player__HassMediaSearchAndPlay with it as search_query.")


def _service_required_cap(
    args: dict, domain: str, service: str, access_key: AccessKeyRecord, hass: HomeAssistant,
) -> str | None:
    """The capability this call needs at admission and again at execution."""
    service_data = args.get("service_data")
    return required_service_cap(
        domain=domain, service=service, service_data=service_data,
        entity_id=gate_entity_ids(domain, service, service_data, args.get("entity_id"), hass),
        device_id=args.get("device_id"),
        area_id=args.get("area_id"), access_key=access_key, hass=hass,
    )


async def _dispatch_no_target_tool_call(
    hass: HomeAssistant,
    access_key: AccessKeyRecord,
    *,
    domain: str,
    service: str,
    service_data: dict,
    resource: str,
    surface_validation_errors: bool,
) -> tuple[dict, Outcome, str]:
    """Call a service that takes no entity target, and map the outcome; it authorizes nothing.

    Covers dual-gate services, the config-reload family and ESPHome user-defined actions. The caller
    chooses whether validation detail is safe to surface.
    """
    # Those have no entities in hass.states, reject an entity_id, or take only device-declared
    # arguments respectively. For NO_TARGET_SERVICES, detail is safe: it describes the caller's own
    # reloadable config after the cap_yaml_edit gate.
    if domain in HIGH_RISK_DOMAINS:
        _LOGGER.info(
            "High-risk service call %s/%s by access key %s",
            domain, service, access_key.name,
        )
    try:
        service_context = household_service_kwargs(hass, domain, service)
        mark_dispatch_started()
        await async_call_action(
            hass, domain, service, service_data, timeout=PROXY_TIMEOUT_SECONDS, **service_context)
    except CallStillRunning:
        body: dict[str, Any] = {"success": True, "partial": True, "verified": None, "message": STILL_RUNNING}
        return _tool_success(json.dumps(body)), "allowed", resource
    except ServiceNotFound:
        # Generic: never confirm or deny service existence.
        return _tool_error("Forbidden."), "denied", resource
    except (ServiceValidationError, vol.Invalid) as err:
        if not surface_validation_errors:
            return _tool_error("Forbidden."), "denied", resource
        return _tool_error(_validation_error_message(err)), "invalid_request", resource
    except Unauthorized:
        return _tool_error("Forbidden."), "denied", resource
    except HomeAssistantError as err:
        failure = _service_failure(err, domain, service, access_key, hass, detail=surface_validation_errors)
        return failure, "invalid_request", resource
    except AuthorityChangedError:
        raise
    except Exception as err:  # noqa: BLE001 - the integration's own library raised
        _LOGGER.warning("%s.%s raised %s after dispatch", domain, service, type(err).__name__)
        failure = _service_failure(err, domain, service, access_key, hass, detail=surface_validation_errors)
        return failure, "invalid_request", resource
    # Nothing to read back: such an action changes no entity's state.
    body = {
        "success": True, "verified": None,
        "note": "Home Assistant accepted the action; an action without a target has no state to read back.",
    }
    return _tool_success(json.dumps(body)), "allowed", resource


async def _execute_music_assistant_library_read(
    args: dict,
    service_data: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    *,
    domain: str,
    service: str,
    resource: str,
) -> tuple[dict, Outcome, str]:
    """Run music_assistant.search or get_library, scoped by its config entry.

    Needs cap_service_response and Read on an entity of that entry; a bad entry is refused alike,
    revealing none. One readable entry may be left out. Output is service-response redacted.
    """
    # These name an entry instead of an entity target and only return a response. The guardrails do not
    # apply because nothing is actuated, and every refusal here is refused-before-write, so an agent
    # turn may correct the call instead of stopping at an unknown outcome.
    if effective_cap(access_key, "cap_service_response") == CAP_DENY:
        return _tool_refused_before_write(_CAP_FORBIDDEN_MESSAGE), "denied", resource
    if any((args.get("entity_id"), args.get("device_id"), args.get("area_id"))):
        return (
            _tool_refused_before_write(f"{domain}.{service} takes config_entry_id in service_data, not an entity_id, device_id or area_id target."),
            "invalid_request", resource,
        )
    readable = music_assistant_readable_entries(hass, access_key)
    entry_id = service_data.get("config_entry_id")
    if entry_id is None and len(readable) == 1:
        service_data = {**service_data, "config_entry_id": readable[0]}
    elif entry_id is None and readable:
        return _tool_refused_before_write("Several Music Assistant servers are readable; pass config_entry_id in service_data."), "invalid_request", resource
    elif entry_id not in readable:
        return _tool_refused_before_write("Forbidden."), "denied", resource
    try:
        async with asyncio.timeout(PROXY_TIMEOUT_SECONDS):
            service_context = household_service_kwargs(hass, domain, service)
            mark_dispatch_started()
            response = await hass.services.async_call(
                domain, service, service_data, blocking=True, return_response=True,
                **service_context,
            )
    except asyncio.TimeoutError:
        return _tool_refused_before_write("Music Assistant did not answer within the timeout window."), "invalid_request", resource
    except ServiceNotFound:
        return _tool_refused_before_write("Forbidden."), "denied", resource
    except (ServiceValidationError, vol.Invalid) as err:
        # Authorized by now; the message is about the caller's own arguments.
        return _tool_refused_before_write(_validation_error_message(err)), "invalid_request", resource
    except Unauthorized:
        return _tool_refused_before_write("Forbidden."), "denied", resource
    except AuthorityChangedError:
        raise
    except Exception as err:  # noqa: BLE001 - the integration's own library raised
        return _tool_refused_before_write(_failure_text(err, domain, service, access_key, hass)), "invalid_request", resource
    body = {"success": True, "service_response": filter_service_response(response, access_key, hass)}
    return _tool_success(json.dumps(body, default=str)), "allowed", resource


async def _execute_call_service(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    *,
    request_id: str = "",
    client_ip: str | None = None,
    rule_approved: bool = False,
    approve_as: tuple[str, dict] | None = None,
) -> tuple[dict, str, str]:
    # Coerced before anything gates on them: service_key and the physical-gate
    # domain check are set-membership tests, so a list-valued domain raises
    # instead of being refused.
    domain = str_arg(args.get("domain"))
    service = str_arg(args.get("service"))
    if not domain or not service:
        return _tool_error("Missing required arguments: domain and service"), "invalid_request", "call_service"
    # Saved approval arguments reach this executor without the request contract.
    if name_error := service_name_error(domain, service):
        return _tool_error(name_error), "invalid_request", "call_service"

    if (dedicated := dedicated_tool_refusal(domain, service)) is not None:
        if dedicated[0] and effective_cap(access_key, dedicated[0]) == CAP_DENY:
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "call_service"
        return _tool_error(dedicated[1]), "invalid_request", "call_service"


    resource = f"service:{domain}/{service}"
    service_key = f"{domain}/{service}"

    required_cap = _service_required_cap(args, domain, service, access_key, hass)
    if required_cap is not None and effective_cap(access_key, required_cap) == CAP_DENY:
        return _tool_error("Forbidden."), "denied", resource

    # Re-run at the executor choke point. Confirm stores caller arguments and a
    # service can register or change its description while approval is pending,
    # so the request-time precheck alone is not an authorization boundary.
    secondary_targets = await unsupported_secondary_targets(
        hass, args.get("service_data"), domain=domain, service=service
    )
    if secondary_targets:
        return (
            _tool_error(secondary_target_error(secondary_targets)),
            "invalid_request",
            resource,
        )
    if templated := template_fields(args.get("service_data")):
        return _tool_error(template_fields_error(templated)), "invalid_request", resource
    if refusal := await named_script_refusal(hass, domain, service):
        return _tool_refused_before_write(refusal), "invalid_request", resource
    # Rechecked for a saved approval: scope, capability and privacy may change while it waits.
    if media := media_read_refusal(domain, args.get("service_data"), access_key, hass, data):
        return _tool_refused_before_write(media[0]), media[1], resource

    check_request_authority()
    entity_id = args.get("entity_id")
    device_id = args.get("device_id")
    area_id = args.get("area_id")
    # Selector-bearing service data has already refused at the shared boundary.
    service_data = _sanitize_service_data(args.get("service_data"))

    local_plan = COMMAND_ROUTING_PLAN_KEY in args
    if not service_plan_is_current(args, hass, data, access_key):
        return _tool_error("Command targets or configuration changed."), "denied", resource

    # DUAL_GATE_SERVICES have no entities in hass.states; routing them through
    # resolve_service_targets always produces an empty list and a spurious 403.
    # The cap_restart gate above is the only permission check required.
    if service_key == "homeassistant/restart" and not service_data:
        # One restart path, so every restart leaves the durable restart receipt.
        return await _execute_restart_ha({}, access_key, hass, data)
    if service_key in DUAL_GATE_SERVICES:
        return await _dispatch_no_target_tool_call(
            hass, access_key, domain=domain, service=service, service_data=service_data,
            resource=resource, surface_validation_errors=False,
        )

    # NO_TARGET_SERVICES are domain-wide config reloads that take no entity target.
    # The normal path below always attaches an explicit entity_id list, which
    # these services' schemas reject, so call them with bare service_data.
    # The cap_yaml_edit gate above is the only permission check required; any
    # entity/device/area the caller passed is ignored (these services have no
    # target semantics). The guardrails do not apply (no entities to govern).
    if service_key in NO_TARGET_SERVICES:
        # surface_validation_errors=True: post-authorization (cap_yaml_edit is
        # already granted) and the message describes the caller's own reloadable
        # config, not hidden state.
        return await _dispatch_no_target_tool_call(
            hass, access_key, domain=domain, service=service, service_data=service_data,
            resource=resource, surface_validation_errors=True,
        )

    if service_key in MUSIC_ASSISTANT_LIBRARY_SERVICES:
        return await _execute_music_assistant_library_read(
            args, service_data, access_key, hass, domain=domain, service=service, resource=resource,
        )

    # ESPHome user-defined actions (esphome.<device>_<action>) take NO entity
    # target: HA builds their schema from only the arguments the device declared,
    # so attaching the flattened entity_id list makes voluptuous reject the call
    # outright, and routing them through resolve_service_targets yields
    # an empty list and a spurious 403. The action is the device's own firmware and
    # can drive anything on it, so it needs write access to everything the device can
    # operate, the capability checked above when the device has a physical entity, and
    # The guardrails over every entity of the device, all or nothing, as a firmware install has.
    # A service no LOADED entry claims falls through to the normal path and refuses
    # uniformly, so a stale registration left behind by an unload reveals nothing.
    if domain == _ESPHOME_DOMAIN:
        esphome_entry = resolve_esphome_user_service(hass, service)
        if esphome_entry is not None:
            if refusal := esphome_entry_refusal(hass, esphome_entry, access_key, service):
                report_refused_entities(hass, access_key, esphome_entry_entities(hass, esphome_entry))
                return _tool_refused_before_write(refusal), "denied", resource
            device_entities = esphome_entry_entities(hass, esphome_entry)
            # An approval binds the device's entities; one that binds none was never shown them.
            if not targets_current(args, device_entities, hass):
                return _tool_error(TARGETS_CHANGED), "denied", resource
            device_constraints: dict[str, Any] = {
                "approval_args": args, "approval_diff": lambda: _build_diff_call_service(args, access_key, hass),
            }
            if approve_as is not None:
                device_constraints.update(approval_tool_name=approve_as[0], approval_args=approve_as[1])
            device_outcome = await async_apply_rules_to_call(
                hass, data, access_key,
                domain=domain, service=service, service_data=service_data, entities=device_entities,
                request_id=request_id, client_ip=client_ip,
                confirm_approved=rule_approved or _approved_exec_ctx.get(), require_all=True,
                **device_constraints,
            )
            if device_outcome.blocked:
                fire_rule_blocked_event(hass, access_key, device_outcome.blocked)
            if device_outcome.decision == "pending":
                return await _pending_or_inline(hass, data, access_key, device_outcome.approval)
            if device_outcome.decision == "deny":
                return _tool_refused_before_write(RULE_DENIED_MESSAGE), "denied", resource
            check_request_authority()
            # A device-defined schema makes a wrong argument NAME the likeliest
            # failure, and the caller can fix it, so validation errors surface.
            return await _dispatch_no_target_tool_call(
                hass, access_key, domain=domain, service=service, service_data=service_data,
                resource=resource, surface_validation_errors=True,
            )

    if not any((entity_id, device_id, area_id)):
        if domain == "esphome":
            return _tool_error("Forbidden."), "denied", resource
        return (
            _tool_error("An explicit entity_id, device_id, or area_id target is required for an entity service. Targetless services outside the supported allowlist are unavailable through call_service."),
            "invalid_request", resource,
        )
    permitted_entities, _visible_count = resolve_service_targets(
        entity_id=entity_id,
        device_id=device_id,
        area_id=area_id,
        service_domain=domain,
        access_key=access_key,
        hass=hass,
    )

    if not permitted_entities and (unreadable := unreadable_group_targets(entity_id, access_key, hass)):
        return _tool_refused_before_write(unreadable_group_error(unreadable)), "denied", resource
    if not permitted_entities:
        _report_refused_targets(args, access_key, hass)
        return _tool_error(_no_target_refusal(args, access_key, hass)), "denied", resource
    if not service_target_binding_valid(domain, service, permitted_entities, hass):
        return _tool_error("Forbidden."), "denied", resource

    # Re-run here for the same reason as the secondary-target check: a service's
    # description can change while an approval is pending.
    if selecting := await script_input_selectors(hass, domain, service, args.get("service_data"), permitted_entities):
        return _tool_refused_before_write(script_input_selector_error(selecting)), "invalid_request", resource
    if unbound := await unbound_service_targets(hass, permitted_entities, domain=domain, service=service):
        return _tool_refused_before_write(unbound_target_error(domain, service, unbound)), "denied", resource
    if refusal := speech_target_refusal(domain, service, entity_id, permitted_entities):
        _report_refused_targets(args, access_key, hass)
        return _tool_refused_before_write(refusal), "denied", resource
    reach = call_reach(domain, service, service_data, permitted_entities, access_key, hass)
    if reach.refusal:
        _report_refused_targets(args, access_key, hass, reach.entities)
        return _tool_refused_before_write(reach.refusal), "denied", resource
    # Rechecked for a saved approval: the file may exist by now, and access may have changed.
    if file := await host_file_refusal(domain, service, service_data, permitted_entities, access_key, hass):
        return _tool_refused_before_write(file[0]), file[1], resource

    if stream_refusal := media_streams.refusal(hass, domain, service, service_data, permitted_entities):
        return _tool_refused_before_write(stream_refusal), "invalid_request", resource

    # A target its own guardrail refuses is gone from the list by now; the call goes on without it.
    _report_refused_targets(args, access_key, hass)
    # A stored script, automation or scene runs as Home Assistant, so the guardrails judge what its
    # steps call now, beside the targets: all or nothing, and an approval binds both.
    started = await stored_body(hass, domain, service, permitted_entities)
    # What a helper drives is judged with the helper, so one refused leaves the other targets; an approval
    # bound it too, and checks it here.
    reached = started.entities if APPROVAL_TARGETS_KEY in args else started.item_entities
    body_only = [entity_id for entity_id in reached if entity_id not in reach.entities]
    judged = [*reach.entities, *body_only]

    if not service_plan_is_current(args, hass, data, access_key, permitted_entities):
        return _tool_error("Command targets or configuration changed."), "denied", resource

    if not targets_current(args, judged, hass):
        return _tool_error(TARGETS_CHANGED), "denied", resource

    # The guardrails run last, on the flattened entity list Phoenix MCP already
    # permitted (targets are always flattened to explicit entity_ids; device_id,
    # area_id and "all" never reach HA). The guardrails never see entities Phoenix MCP
    # denied; it can drop entities, gate the whole call for confirmation, or
    # block outright.
    exact_approval = APPROVAL_TARGETS_KEY in args or _approved_exec_ctx.get()
    every_target = (local_plan or exact_approval or service_key == TTS_SPEAK_SERVICE or reach.every_target
                    or bool(body_only))
    local_constraints: dict[str, Any] = {"require_all": True} if every_target else {}
    if local_plan or reach.every_target or body_only:
        # The approval runs this call; what it reaches beyond its targets is not dispatched to.
        local_constraints["approval_args"] = args
    # A web address outside the home waits for a person even on Allow (the gate judges the data).
    if reach.every_target or body_only or outside_hosts(service_data, home_hosts(hass)):
        local_constraints["approval_diff"] = lambda: _build_diff_call_service(args, access_key, hass)
    if approve_as is not None:
        local_constraints.update(approval_tool_name=approve_as[0], approval_args=approve_as[1])
    rule_outcome = await async_apply_rules_to_call(
        hass, data, access_key,
        domain=domain, service=service, service_data=service_data,
        entities=judged,
        request_id=request_id, client_ip=client_ip,
        confirm_approved=rule_approved or _approved_exec_ctx.get(), body=started,
        **local_constraints,
    )
    if rule_outcome.blocked:
        fire_rule_blocked_event(hass, access_key, rule_outcome.blocked)
    if rule_outcome.decision == "pending":
        # Same holding behaviour as a capability confirm (tool_common._gate):
        # one definition, so the two kinds of gate cannot answer differently.
        return await _pending_or_inline(hass, data, access_key, rule_outcome.approval)
    if rule_outcome.decision == "deny":
        return _tool_refused_before_write(RULE_DENIED_MESSAGE), "denied", resource
    check_request_authority()
    if not reach.every_target:
        permitted_entities = [entity_id for entity_id in rule_outcome.entities if entity_id not in body_only]
    if not service_target_binding_valid(domain, service, permitted_entities, hass):
        return _tool_error("Forbidden."), "denied", resource
    if not service_plan_is_current(args, hass, data, access_key, permitted_entities):
        return _tool_error("Command targets or configuration changed."), "denied", resource

    if not targets_current(args, judged if (reach.every_target or body_only) else permitted_entities, hass):
        return _tool_error(TARGETS_CHANGED), "denied", resource

    if domain in HIGH_RISK_DOMAINS:
        _LOGGER.info(
            "High-risk service call %s/%s by access key %s",
            domain, service, access_key.name,
        )

    call_data = dict(service_data)
    dispatched = permitted_entities
    if service_key == TTS_SPEAK_SERVICE:
        call_data[TTS_SPEAK_PLAYER_FIELD] = speech_players(permitted_entities)
        dispatched = speech_engines(permitted_entities)
    call_data["entity_id"] = entity_id_argument(hass, domain, service, dispatched, service_data)

    use_return_response = False
    if effective_cap(access_key, "cap_service_response") != CAP_DENY:
        try:
            handler = hass.services.async_services().get(domain, {}).get(service)
            use_return_response = (
                handler is not None and
                getattr(handler, "supports_response", None) not in (None, SupportsResponse.NONE)
            )
        except Exception as exc:
            log_fail_open(_LOGGER, "a service's response support could not be read, so it is called without a response", exc)

    # HA runs this same check before the handler, so a failure here proves nothing
    # ran: an agent turn can correct the call instead of stopping at an unknown outcome.
    registered = hass.services.async_services().get(domain, {}).get(service)
    if registered is not None and registered.schema is not None:
        try:
            registered.schema(dict(call_data))
        except vol.Invalid as err:
            return _tool_refused_before_write(_validation_error_message(err)), "invalid_request", resource

    # Read before the install starts, while the update is still pending: a sleeping device's
    # wake-up step is what the person needs while it waits.
    install_messages = await update_messages(hass, permitted_entities) if service_key == UPDATE_INSTALL_SERVICE else []
    try:
        service_context = household_service_kwargs(hass, domain, service)
        mark_dispatch_started()
        svc_response = await async_call_action(
            hass, domain, service, call_data, timeout=PROXY_TIMEOUT_SECONDS, return_response=use_return_response,
            stop_if=lambda: media_streams.never_started(hass, domain, service, permitted_entities),
            **service_context,
        )
    except CallStillRunning as late:
        if late.stopped:
            stopped = media_streams.stopped_play(hass, domain, service, service_data, permitted_entities)
            return _tool_refused_before_write(stopped), "invalid_request", resource
        return (
            _tool_success(json.dumps({
                "success": True,
                "partial": True,
                "message": STILL_RUNNING,
                **({"update_messages": install_messages} if install_messages else {}),
            })),
            "allowed",
            resource,
        )
    except ServiceNotFound:
        # For most domains, return a generic error: never confirm or deny
        # service existence (no enumeration oracle). But for a curated set of
        # core actuator domains (DOMAIN_SERVICE_HINTS), name the valid core service
        # verbs so an agent that guessed the wrong one (e.g. valve.open instead of
        # valve.open_valve) can self-correct. This is leak-safe: the catch is
        # post-authorization (the access key already proved WRITE on an entity in this
        # domain) and the verbs come from a hardcoded public HA-core list, not a
        # live hass.services lookup, so nothing hidden is revealed.
        hint = _service_not_found_hint(domain, service)
        if hint is not None:
            return _tool_error(hint[0]), "invalid_request", resource
        return _tool_error("Forbidden."), "denied", resource
    except ServiceNotSupported as err:
        # Raised while Home Assistant picks the targets, before any entity runs the action, so
        # nothing was written and the model can try another entity or action.
        return _tool_refused_before_write(_validation_error_message(err)), "invalid_request", resource
    except ServiceValidationError as err:
        # The access key already holds WRITE on this entity and invoked a real service;
        # a validation error is about the caller's own argument (e.g. an
        # out-of-range setpoint), not about hidden entities or services, so it is
        # safe to surface and lets the agent self-correct instead of reading it as
        # a permission denial. (ServiceNotFound subclasses ServiceValidationError
        # but is caught above and stays generic, preserving the no-oracle rule.)
        return _tool_error(_validation_error_message(err)), "invalid_request", resource
    except vol.Invalid as err:
        # hass.services.async_call validates service_data against the target
        # service's own schema with plain voluptuous, and re-raises vol.Invalid/
        # MultipleInvalid unwrapped rather than as a HomeAssistantError (e.g. a
        # service whose schema does not accept entity_id at all, called with a
        # resolved entity target still attached). The ServiceValidationError/
        # HomeAssistantError handlers above do not catch it, since vol.Invalid
        # subclasses neither; unhandled it would reach the dispatch-level safety
        # net as a bare "Internal error" and lose the actionable detail
        # voluptuous provides. Safe to surface for the same reason as
        # ServiceValidationError: it describes the caller's own argument shape,
        # not hidden state.
        return _tool_error(_validation_error_message(err)), "invalid_request", resource
    except Unauthorized:
        return _tool_error("Forbidden."), "denied", resource
    except HomeAssistantError as err:
        if unsupported := media_streams.refused_stream(hass, domain, service, service_data, permitted_entities, err):
            return _tool_refused_before_write(unsupported), "invalid_request", resource
        # A scene, script or automation runs other entities' actions, so its failure can name
        # what this key cannot read.
        failure = _service_failure(err, domain, service, access_key, hass, detail=domain not in PRIMARY_ENTITY_DOMAINS,
                                   hint=_play_by_name_hint(domain, service, call_data))
        return failure, "invalid_request", resource
    except AuthorityChangedError:
        raise
    except Exception as err:  # noqa: BLE001 - the integration's own library raised
        _LOGGER.warning("%s.%s raised %s after dispatch", domain, service, type(err).__name__)
        failure = _service_failure(err, domain, service, access_key, hass, detail=domain not in PRIMARY_ENTITY_DOMAINS,
                                   hint=_play_by_name_hint(domain, service, call_data))
        return failure, "invalid_request", resource

    remember_generated_image(data, access_key, service_key, svc_response)
    body: dict[str, Any] = {"success": True}
    if install_messages:
        body["update_messages"] = install_messages
    if local_plan:

        body["state_verification"] = await async_verify_command_state(
            hass, data, access_key, args[COMMAND_ROUTING_PLAN_KEY],
        )
        check_request_authority()
        access_key = RequestAuthority(hass, data, access_key.id, access_key.access_key_hash).current_access_key()
    svc_response = media_listing_response(svc_response, access_key, hass, data)
    filtered_response = filter_service_response(svc_response, access_key, hass) if svc_response is not None else None
    if filtered_response is not None:
        body["service_response"] = filtered_response
    try:
        body["targets"] = _service_call_targets(permitted_entities, access_key, hass)
    except Exception as exc:  # the effect already happened; the report is optional
        log_fail_open(_LOGGER, "a call_service receipt does not list its targets", exc)

    return _tool_success(json.dumps(body, default=str)), "allowed", resource


def _service_call_targets(entity_ids: list[str], access_key: AccessKeyRecord, hass: HomeAssistant) -> dict[str, Any]:
    """Name what the call acted on and how each target reads right after it.

    All were already writable by this key, so nothing hidden is revealed. HA skips an unavailable
    target without failing, so those are listed separately.
    """
    states: list[dict[str, Any]] = []
    unavailable: list[str] = []
    for entity_id in entity_ids:
        if resolve(entity_id, access_key, hass) not in (Permission.READ, Permission.WRITE):
            continue
        state = hass.states.get(entity_id)
        value = state.state if state is not None else None
        if value in (None, "unavailable"):
            unavailable.append(entity_id)
        if len(states) < SERVICE_RESULT_STATES_MAX:
            states.append({"entity_id": entity_id, "state": value})
    result: dict[str, Any] = {"count": len(entity_ids), "states_after_call": states}
    if len(entity_ids) > len(states):
        result["states_omitted"] = len(entity_ids) - len(states)
    if unavailable:
        result["unavailable"] = unavailable[:SERVICE_RESULT_STATES_MAX]
    return result


@write_boundary
async def _execute_call_service_rule_approved(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Re-run a service call a Confirm guardrail held, once approved."""
    # Registered under RULE_APPROVED_EXECUTOR but never dispatchable from the tool router, so a key
    # cannot reach this path itself. Scope and the guardrails re-run, and only Confirm counts as
    # satisfied, so an entity since made Read-only or hidden is still refused.
    return await _execute_call_service(args, access_key, hass, data, rule_approved=True)


# --- Diff builders for Confirm-eligible tools ---------------------------------
# Each builder produces the structured payload shown in the admin Approvals UI.
# Diffs are best-effort: anything missing or non-fatal renders an empty preview
# rather than blocking creation of the pending approval.


_NOTES_ALERT = re.compile(r"<ha-alert\b[^>]*>(.*?)</ha-alert>", re.IGNORECASE | re.DOTALL)
_NOTES_TAG = re.compile(r"<[^>]+>")
# HTML that release notes use for structure, kept as the Markdown the panel renders: a link to an
# http(s) address, list items, headings, and line and paragraph breaks.
_NOTES_LINK = re.compile(r"""<a\b[^>]*?\bhref\s*=\s*["'](https?://[^"'\s]+)["'][^>]*>(.*?)</a\s*>""", re.IGNORECASE | re.DOTALL)
_NOTES_ITEM = re.compile(r"<li\b[^>]*>", re.IGNORECASE)
_NOTES_HEADING = re.compile(r"<h[1-6]\b[^>]*>(.*?)</h[1-6]\s*>", re.IGNORECASE | re.DOTALL)
_NOTES_BREAK = re.compile(r"<br\s*/?>|</tr\s*>", re.IGNORECASE)
_NOTES_BLOCK_END = re.compile(r"</(?:p|div|ul|ol|table)\s*>", re.IGNORECASE)


def _notes_link(match: re.Match[str]) -> str:
    label = " ".join(_NOTES_TAG.sub("", match[2]).split()).replace("[", "(").replace("]", ")")
    # The address is checked as the panel will read it, after the entities are decoded below.
    if web_link(html.unescape(match[1]), schemes=("https", "http")) is None:
        return label
    return f"[{label}]({match[1]})" if label else match[1]


def _plain_notes(text: str) -> str:
    """Release notes as Markdown: an HTML list, heading or link becomes its Markdown, other tags are
    dropped (an alert box keeps its words), entities decoded, secrets redacted, capped."""
    if "<" in text:
        text = _NOTES_ALERT.sub(r"\1", text)
        text = _NOTES_LINK.sub(_notes_link, text)
        text = _NOTES_HEADING.sub(lambda m: "\n\n### " + " ".join(_NOTES_TAG.sub("", m[1]).split()) + "\n\n", text)
        text = _NOTES_ITEM.sub("\n- ", text)
        text = _NOTES_BLOCK_END.sub("\n\n", _NOTES_BREAK.sub("\n", text))
        text = html.unescape(_NOTES_TAG.sub("", text))
        lines = [" ".join(line.split()) for line in text.splitlines()]
        text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines))
    plain = str(redact_secrets_in_text(text.strip()) or "")
    return plain if len(plain) <= UPDATE_NOTES_MAX_CHARS else plain[:UPDATE_NOTES_MAX_CHARS].rstrip() + "..."


async def update_reviews(hass: HomeAssistant, entity_ids: list[str]) -> list[dict[str, Any]]:
    """What a person reads before an update installs, per update entity, as Home Assistant's dialog shows it.

    Each row has the entity, its release notes as text (or its release summary), a link to the
    release when the entity names a plain http(s) one (``web_link``), and from Core 2026.12 what its integration asks
    a person to do first, in Core's language: wake a sleeping Z-Wave device, keep it powered. Core
    gives messages only while an update is pending, for an entity that offers release notes.
    Bounded in time and count, and never fails the caller; an entity with nothing to show is left out.
    """
    rows: list[dict[str, Any]] = []
    try:
        async with asyncio.timeout(UPDATE_MESSAGES_SECONDS):
            for entity_id in [item for item in entity_ids if item.startswith("update.")][:UPDATE_MESSAGES_MAX_ENTITIES]:
                state = hass.states.get(entity_id)
                attributes = state.attributes if state is not None else {}
                row: dict[str, Any] = {"entity_id": entity_id}
                try:
                    answer = await async_ws_command(hass, "update/release_notes", {"entity_id": entity_id})
                except WsDispatchError:  # no release notes, unavailable, or not this Core's command
                    answer = None
                # Core 2026.12 answers an object with the notes and messages; before, the notes alone.
                answer = answer if isinstance(answer, dict) else {"release_notes": answer} if isinstance(answer, str) else {}
                messages = []
                for item in answer.get("messages") or []:
                    text = item.get("message") if isinstance(item, dict) else None
                    if isinstance(text, str) and text.strip():
                        messages.append({"severity": str(item.get("severity") or "info"),
                                         "message": redact_diagnostics(text.strip()[:UPDATE_MESSAGE_MAX_CHARS])})
                if messages:
                    row["messages"] = messages
                notes = answer.get("release_notes") or attributes.get("release_summary")
                if isinstance(notes, str) and (notes := _plain_notes(notes)):
                    row["notes"] = notes
                if url := web_link(attributes.get("release_url"), schemes=("https", "http")):
                    row["url"] = url
                if len(row) > 1:
                    rows.append(row)
    except TimeoutError:
        _LOGGER.debug("Update release notes were not read in time")
    return rows


async def update_messages(hass: HomeAssistant, entity_ids: list[str]) -> list[dict[str, str]]:
    """Only what each update's integration asks a person to do first, for the agent's reply.

    The notes themselves are outside text and stay with the person who approves.
    """
    return [{"entity_id": row["entity_id"], **message}
            for row in await update_reviews(hass, entity_ids) for message in row.get("messages", [])]


async def _build_diff_with_update_messages(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant,
                                           entity_ids: list[str], hosts: list[str] | None = None) -> dict:
    """The call_service diff, with each update's release notes and what its integration asks first."""
    diff = _build_diff_call_service(args, access_key, hass, hosts)
    if reviews := await update_reviews(hass, entity_ids):
        diff["preview"]["update_notes"] = reviews
    return diff


def _build_diff_call_service(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, hosts: list[str] | None = None,
) -> dict:
    """Diff for call_service. Resolves entity targets read-only and lists service params.

    ``hosts`` names the web addresses outside the home that sent the call to a person.
    """
    domain = args.get("domain", "")
    service = args.get("service", "")
    # Sanitised like the executor's, so the approver reviews the call that will
    # run. Showing a selector the executor strips would describe a call reaching
    # a whole floor and invite a rejection of something that never had that reach.
    service_data = _sanitize_service_data(args.get("service_data"))
    entity_arg = args.get("entity_id")
    if isinstance(entity_arg, str):
        entity_ids: list[str] = [entity_arg]
    elif isinstance(entity_arg, list):
        entity_ids = [e for e in entity_arg if isinstance(e, str)]
    else:
        entity_ids = []
    preview = {
        "domain": domain,
        "service": service,
        "service_data": service_data,
        "requested_entity_ids": entity_ids,
        "device_id": args.get("device_id"),
        "area_id": args.get("area_id"),
    }
    # Read-only target resolution for the guardrail note; the executor re-resolves
    # at approve time. Dual-gate and no-target reloads have no targets and
    # resolve to nothing, so they never carry the note.
    resolved, _count = resolve_service_targets(
        entity_id=args.get("entity_id"), device_id=args.get("device_id"),
        area_id=args.get("area_id"), service_domain=domain,
        access_key=access_key, hass=hass,
    )
    preview.update(todo_removal_review(hass, domain, service, service_data, resolved))
    if hosts:
        preview.update(web_address_review(hosts))
    reach = call_reach(domain, service, service_data, resolved, access_key, hass)
    if domain == _ESPHOME_DOMAIN and (device := resolve_esphome_user_service(hass, service)) is not None:
        # A device action reaches everything on its device, which the approval binds.
        reach = CallReach(esphome_entry_entities(hass, device))
    if also_reaches := [entity_id for entity_id in reach.entities if entity_id not in resolved]:
        preview["also_reaches"] = also_reaches
    rules_note = _rule_confirm_annotation(access_key, hass, [(domain, service, reach.entities)])
    if rules_note:
        preview["rules"] = rules_note
    return {
        "kind": "service_preview",
        **_summary("call_service.rules" if rules_note else "call_service",
                   domain=domain, service=service),
        "target": {"type": "service", "id": f"{domain}/{service}", "label": f"{domain}.{service}"},
        "preview": preview,
    }
