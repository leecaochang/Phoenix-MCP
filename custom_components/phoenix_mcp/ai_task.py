"""Phoenix MCP as Home Assistant AI Task entities.

``ai_task.generate_data`` (Phoenix MCP Data Generation) runs through Phoenix's model loop on a
chosen access key's scope, so permissions, guardrails, approvals and audit apply. A confirm-gated
action degrades to queued and the task never blocks. A ``structure`` is converted to JSON,
requested from the model, and validated. Pictures are taken while the model sees images.

``ai_task.generate_image`` (Phoenix MCP Image Generation) calls the chosen account's image API
under its own bound key, with no tools (llm/image_generation.py).

``ai_task.evaluate`` is a second, opt-in entity answered by the decision provider
(routing/decision_evaluation.py). It exists only on a Home Assistant that has the feature.

The file name is the platform registration. The ``homeassistant.components.ai_task`` import is
guarded, and async_generate_ai_task_data does not touch the base class.
"""
from __future__ import annotations

from copy import deepcopy

import logging
from collections.abc import Callable
from typing import Any, NamedTuple

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import chat_session, entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util.json import json_loads

import asyncio
import base64
import hashlib
from pathlib import Path
import time

from .agent_chat import AiTaskError, async_run_ai_task
from .agent_turn import _current_dispatch_access_key
from .audit import Outcome, generate_request_id
from .const import AI_TASK_CLIENT_IP, AI_TASK_GENERATED_IMAGES_KEPT, DOMAIN, PERSONA_HOME_COMPANION
from .catalog_text import LocalizedReason
from .picture_header import image_kind_and_size
from .component_guard import require_component
from .redaction import _scrub_log_text
from .helpers import instance_base_url as _base_url, log_request
from .household_authority import household_scope
from .llm.accounts import _get_secret_store, loaded_account, loaded_decision_account
from .llm.factory import build_provider
from .llm.image_generation import (
    GeneratedImage, ImageGenerationError, async_generate_image, image_attachments_supported,
    image_generation_supported,
)
from .provider_constants import (
    AGENT_CHAT_ATTACHMENT_MAX_BYTES, AGENT_CHAT_ATTACHMENT_MAX_COUNT, AGENT_CHAT_ATTACHMENT_MAX_EDGE_PX,
    AGENT_CHAT_ATTACHMENT_MAX_TOTAL_BYTES,
)
from .tools.camera import media_read_refusal
from .request_authority import AuthorityChangedError, acting_model_scope, note_acting_model
from .routing.decision_evaluation import async_evaluate, decisions_configured
from .schema_compat import schema_engine

_LOGGER = logging.getLogger(__name__)

# ai_task's import chain reaches camera and then turbojpeg, which an install that
# never loaded camera may not have. Guard it so Phoenix MCP setup never crashes;
# the entity class is defined only when it imports, and async_setup_entry no-ops otherwise.
try:
    from homeassistant.components import ai_task as _ai_task

    _AI_TASK_AVAILABLE = True
except ImportError:  # pragma: no cover - camera requirement not installed
    _ai_task = None  # type: ignore[assignment]
    _AI_TASK_AVAILABLE = False

# Concurrent tasks are independent; do not serialize them behind one another.
PARALLEL_UPDATES = 0


def ai_task_supported() -> bool:
    return _AI_TASK_AVAILABLE


_PREFERENCES_UNAVAILABLE = LocalizedReason(
    "Home Assistant's AI suggestions settings aren't available on this installation.", "aiTaskPreferencesUnavailable")


class AiTaskSetupError(Exception):
    """A one-click default-entity operation could not complete."""


_GENERATE_SUFFIX = "ai_task"
_EVALUATE_SUFFIX = "ai_evaluate"
_IMAGE_SUFFIX = "ai_image"
# What follows the config entry id in each AI Task entity's unique id.
AI_TASK_SUFFIXES = (_GENERATE_SUFFIX, _EVALUATE_SUFFIX, _IMAGE_SUFFIX)
_IMAGE_AUDIT_METHOD = "ai_task/generate_image"
_DATA_PICTURES_AUDIT_METHOD = "ai_task/generate_data"
# How long, and how often, Phoenix looks for the file Home Assistant saves a picture as.
_SAVED_PICTURE_POLLS = 20
_SAVED_PICTURE_POLL_SECONDS = 0.5
_MIB = 1024 * 1024


def _ai_task_entity_id(hass: HomeAssistant, entry_id: str, suffix: str = _GENERATE_SUFFIX) -> str | None:
    """The registered entity_id of one of Phoenix's AI Task entities, or None if absent."""
    return er.async_get(hass).async_get_entity_id("ai_task", DOMAIN, f"{entry_id}_{suffix}")


def _loaded_ai_task_entity_id(hass: HomeAssistant, entry_id: str, suffix: str = _GENERATE_SUFFIX) -> str | None:
    """Return an entity eligible for selection, excluding registry-only leftovers."""
    if not _AI_TASK_AVAILABLE or "ai_task" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.ai_task.const import DATA_COMPONENT

    entity_id = _ai_task_entity_id(hass, entry_id, suffix)
    component = hass.data.get(DATA_COMPONENT)
    if entity_id is None or component is None or component.get_entity(entity_id) is None:
        return None
    return entity_id


def _ai_task_preferences(hass: HomeAssistant) -> Any:
    """HA's AITaskPreferences object (holds gen_data_entity_id), or None."""
    try:
        require_component(hass, "ai_task")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.ai_task.const import DATA_PREFERENCES
    except ImportError:  # pragma: no cover - camera requirement not installed
        return None
    return hass.data.get(DATA_PREFERENCES)


def ai_task_preferred_status(hass: HomeAssistant, entry) -> dict:
    """Return the 'Data generation tasks' default versus Phoenix's entity, for the panel.

    Keys: supported, entity_id (null until configured), gen_data_entity_id, gen_data_name and
    is_preferred.
    """
    entity_id = _loaded_ai_task_entity_id(hass, entry.entry_id)
    prefs = _ai_task_preferences(hass)
    current = getattr(prefs, "gen_data_entity_id", None) if prefs is not None else None
    name = None
    if current:
        state = hass.states.get(current)
        name = state.name if state else current
    return {
        "supported": _AI_TASK_AVAILABLE and prefs is not None,
        "entity_id": entity_id,
        "gen_data_entity_id": current,
        "gen_data_name": name,
        "is_preferred": entity_id is not None and current == entity_id,
    }


def set_ai_task_preferred(hass: HomeAssistant, entry) -> dict:
    """Make Phoenix MCP Data Generation HA's default 'Data generation tasks' entity.

    Requires the entity to be loaded (fully configured). Overwrites the prior default,
    which the panel confirms first. Raises AiTaskSetupError otherwise; returns the new status.
    """
    entity_id = _loaded_ai_task_entity_id(hass, entry.entry_id)
    if entity_id is None:
        raise AiTaskSetupError(LocalizedReason(
            "Set up and enable Phoenix MCP Data Generation first, with an access key, provider, and model.",
            "aiTaskNotConfigured",
        ))
    prefs = _ai_task_preferences(hass)
    if prefs is None:
        raise AiTaskSetupError(_PREFERENCES_UNAVAILABLE)
    prefs.async_set_preferences(gen_data_entity_id=entity_id)
    return ai_task_preferred_status(hass, entry)


def clear_ai_task_preferred(hass: HomeAssistant, entry) -> dict:
    """Clear the default 'Data generation tasks' entity if it is Phoenix MCP's. Best-effort."""
    entity_id = _ai_task_entity_id(hass, entry.entry_id)
    prefs = _ai_task_preferences(hass)
    if prefs is not None and entity_id is not None and prefs.gen_data_entity_id == entity_id:
        prefs.async_set_preferences(gen_data_entity_id=None)
    return ai_task_preferred_status(hass, entry)


def ai_evaluate_preferred_status(hass: HomeAssistant, entry) -> dict:
    """Return the 'Decisions' default versus Phoenix's entity, for the panel.

    Keys: entity_id (null until configured), evaluate_entity_id, evaluate_name and is_preferred.
    """
    entity_id = _loaded_ai_task_entity_id(hass, entry.entry_id, _EVALUATE_SUFFIX)
    prefs = _ai_task_preferences(hass)
    current = getattr(prefs, "evaluate_entity_id", None) if prefs is not None else None
    state = hass.states.get(current) if current else None
    return {
        "entity_id": entity_id,
        "evaluate_entity_id": current,
        "evaluate_name": (state.name if state else current) if current else None,
        "is_preferred": entity_id is not None and current == entity_id,
    }


def set_ai_evaluate_preferred(hass: HomeAssistant, entry) -> dict:
    """Make Phoenix's Decisions entity HA's default, overwriting any prior one.

    Raises AiTaskSetupError unless the entity is loaded; returns the new status.
    """
    entity_id = _loaded_ai_task_entity_id(hass, entry.entry_id, _EVALUATE_SUFFIX)
    if entity_id is None:
        raise AiTaskSetupError(LocalizedReason(
            "Enable Phoenix MCP Decisions with an access key first.", "aiDecisionsNotConfigured",
        ))
    prefs = _ai_task_preferences(hass)
    if prefs is None:
        raise AiTaskSetupError(_PREFERENCES_UNAVAILABLE)
    prefs.async_set_preferences(evaluate_entity_id=entity_id)
    return ai_evaluate_preferred_status(hass, entry)


def clear_ai_evaluate_preferred(hass: HomeAssistant, entry) -> dict:
    """Clear the default 'Decisions' entity if it is Phoenix MCP's. Best-effort."""
    entity_id = _ai_task_entity_id(hass, entry.entry_id, _EVALUATE_SUFFIX)
    prefs = _ai_task_preferences(hass)
    if entity_id is not None and getattr(prefs, "evaluate_entity_id", None) == entity_id:
        prefs.async_set_preferences(evaluate_entity_id=None)
    return ai_evaluate_preferred_status(hass, entry)


def ai_image_preferred_status(hass: HomeAssistant, entry) -> dict:
    """Return the 'Image generation tasks' default versus Phoenix's entity, for the panel.

    Keys: entity_id (null until configured), gen_image_entity_id, gen_image_name and is_preferred.
    """
    entity_id = _loaded_ai_task_entity_id(hass, entry.entry_id, _IMAGE_SUFFIX)
    prefs = _ai_task_preferences(hass)
    current = getattr(prefs, "gen_image_entity_id", None) if prefs is not None else None
    state = hass.states.get(current) if current else None
    return {
        "entity_id": entity_id,
        "gen_image_entity_id": current,
        "gen_image_name": (state.name if state else current) if current else None,
        "is_preferred": entity_id is not None and current == entity_id,
    }


def set_ai_image_preferred(hass: HomeAssistant, entry) -> dict:
    """Make Phoenix's Image Generation entity HA's default, overwriting any prior one.

    Raises AiTaskSetupError unless the entity is loaded; returns the new status.
    """
    entity_id = _loaded_ai_task_entity_id(hass, entry.entry_id, _IMAGE_SUFFIX)
    if entity_id is None:
        raise AiTaskSetupError(LocalizedReason(
            "Set up and enable Phoenix MCP Image Generation first, with an access key, provider, and model.",
            "aiImageNotConfigured",
        ))
    prefs = _ai_task_preferences(hass)
    if prefs is None:
        raise AiTaskSetupError(_PREFERENCES_UNAVAILABLE)
    prefs.async_set_preferences(gen_image_entity_id=entity_id)
    return ai_image_preferred_status(hass, entry)


def clear_ai_image_preferred(hass: HomeAssistant, entry) -> dict:
    """Clear the default 'Image generation tasks' entity if it is Phoenix MCP's. Best-effort."""
    entity_id = _ai_task_entity_id(hass, entry.entry_id, _IMAGE_SUFFIX)
    prefs = _ai_task_preferences(hass)
    if entity_id is not None and getattr(prefs, "gen_image_entity_id", None) == entity_id:
        prefs.async_set_preferences(gen_image_entity_id=None)
    return ai_image_preferred_status(hass, entry)


def _is_fully_configured(settings: Any) -> bool:
    return bool(
        settings.ai_task_enabled and settings.ai_task_access_key_id
        and settings.ai_task_provider_id and settings.ai_task_model
    )


def _image_configured(settings: Any) -> bool:
    return bool(
        settings.ai_image_enabled and settings.ai_image_access_key_id
        and settings.ai_image_provider_id and settings.ai_image_model
    )


def _data_sees_pictures(hass: HomeAssistant) -> bool:
    """Whether the Data Generation model is confirmed to see images, from loaded settings only."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return False
    settings = data.store.get_settings()
    if not _is_fully_configured(settings):
        return False
    cfg = loaded_account(hass, settings.ai_task_provider_id, settings.ai_task_model)
    return cfg is not None and cfg.vision is True


def _image_takes_pictures(hass: HomeAssistant) -> bool:
    """Whether the Image Generation account's image API takes source pictures."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return False
    settings = data.store.get_settings()
    cfg = loaded_account(hass, settings.ai_image_provider_id, settings.ai_image_model) \
        if _image_configured(settings) else None
    return cfg is not None and image_attachments_supported(cfg.kind)


def _read_pictures(attachments: list[Any]) -> list[dict[str, str]]:
    """Read and check a task's pictures in the executor; return them as base64 with their type.

    Raises HomeAssistantError for anything but a JPEG, PNG or GIF picture, or past the count,
    size or dimension limits Agent Chat applies.
    """
    if len(attachments) > AGENT_CHAT_ATTACHMENT_MAX_COUNT:
        raise HomeAssistantError(f"Attach at most {AGENT_CHAT_ATTACHMENT_MAX_COUNT} pictures to one task.")
    images: list[dict[str, str]] = []
    total = 0
    for attachment in attachments:
        path = getattr(attachment, "path", None)
        if path is None or not str(getattr(attachment, "mime_type", "") or "").startswith("image/"):
            raise HomeAssistantError("Attach pictures only: a JPEG, PNG or GIF image.")
        if path.stat().st_size > AGENT_CHAT_ATTACHMENT_MAX_BYTES:
            raise HomeAssistantError(
                f"An attached picture is larger than {AGENT_CHAT_ATTACHMENT_MAX_BYTES // _MIB} MB.")
        with path.open("rb") as file:
            raw = file.read(AGENT_CHAT_ATTACHMENT_MAX_BYTES + 1)
        if len(raw) > AGENT_CHAT_ATTACHMENT_MAX_BYTES:
            raise HomeAssistantError(
                f"An attached picture is larger than {AGENT_CHAT_ATTACHMENT_MAX_BYTES // _MIB} MB.")
        header = image_kind_and_size(raw)
        if header is None:
            raise HomeAssistantError("Attach pictures only: a JPEG, PNG or GIF image.")
        kind, width, height = header
        if not (0 < width <= AGENT_CHAT_ATTACHMENT_MAX_EDGE_PX and 0 < height <= AGENT_CHAT_ATTACHMENT_MAX_EDGE_PX):
            raise HomeAssistantError(
                f"An attached picture is larger than {AGENT_CHAT_ATTACHMENT_MAX_EDGE_PX} pixels on a side.")
        total += len(raw)
        if total > AGENT_CHAT_ATTACHMENT_MAX_TOTAL_BYTES:
            raise HomeAssistantError(
                f"The attached pictures are larger than {AGENT_CHAT_ATTACHMENT_MAX_TOTAL_BYTES // _MIB} MB together.")
        images.append({"data": base64.b64encode(raw).decode("ascii"), "mime_type": kind})
    return images


class _PictureRefusal(HomeAssistantError):
    """A task's pictures were refused; ``outcome`` is the audit outcome."""

    def __init__(self, message: str, outcome: Outcome) -> None:
        super().__init__(message)
        self.outcome = outcome


def _picture_sources(attachments: list[Any] | None) -> list[str]:
    """What each attached picture names: its camera or image entity ID, else its media ID."""
    sources: list[str] = []
    for item in attachments or []:
        content_id = getattr(item, "media_content_id", None)
        if isinstance(content_id, str):
            domain, _, identifier = content_id.removeprefix("media-source://").partition("/")
            sources.append(identifier if domain in ("camera", "image") and identifier else content_id)
    return sources


def _matching_pictures(attachments: list[Any], digests: list[bytes]) -> list[str]:
    """The media IDs of the attached files whose bytes match one of ``digests``. Executor only."""
    matching: list[str] = []
    for item in attachments:
        try:
            with item.path.open("rb") as file:
                raw = file.read(AGENT_CHAT_ATTACHMENT_MAX_BYTES + 1)
        except OSError:
            continue
        if hashlib.sha256(raw).digest() in digests:
            matching.append(item.media_content_id)
    return matching


async def _remember_own_pictures(hass: HomeAssistant, data: Any, access_key: Any, attachments: list[Any]) -> None:
    """Remember the attached files that this key's Image Generation entity made, so the key may attach them.

    Home Assistant names the file after the entity returns the picture, so only its bytes identify it.
    A Home Companion key attaches no picture, its own included.
    """
    if access_key.persona == PERSONA_HOME_COMPANION:
        return
    digests = data.generated_image_digests.get(access_key.id)
    candidates = [item for item in attachments if getattr(item, "path", None) is not None
                  and str(getattr(item, "media_content_id", "")).startswith("media-source://ai_task/")]
    if not digests or not candidates or len(candidates) > AGENT_CHAT_ATTACHMENT_MAX_COUNT:
        return
    own = await hass.async_add_executor_job(_matching_pictures, candidates, list(digests))
    kept = [item for item in data.generated_images.get(access_key.id, []) if item not in own]
    data.generated_images[access_key.id] = [*kept, *own][-AI_TASK_GENERATED_IMAGES_KEPT:]


async def _task_pictures(hass: HomeAssistant, data: Any, access_key: Any, attachments: list[Any] | None,
                         *, entity_id: str | None, method: str) -> list[dict[str, str]]:
    """The task's pictures, once the bound key may read each one; refusals raise _PictureRefusal.

    Home Assistant has already checked a known user's read access. The key decides what its model
    may see as it does for an agent's attachment: a camera or image entity it may read, or a
    picture it generated. The pictures named, never their bytes, go in the Conversation Log and in
    one ``method`` audit row under the key, sent or refused.
    """
    if not attachments:
        return []
    sources = _picture_sources(attachments)

    request_id = generate_request_id()

    def audit(outcome: Outcome, code: str | None = None) -> None:
        payload: dict[str, Any] = {"entity_ids": sources}
        if code:
            payload["reason"] = code
        if method == _DATA_PICTURES_AUDIT_METHOD:
            # The row and the conversation share the ID, so the audit log can open the conversation.
            record_current("pictures_refused" if outcome != "allowed" else "pictures_sent",
                           {"entity_ids": sources}, request_id=request_id, outcome=outcome)
        elif outcome != "allowed":
            record_current("pictures_refused", {"entity_ids": sources}, outcome=outcome)
        log_request(data, access_key, request_id=request_id, method=method, resource=entity_id or "",
                    outcome=outcome, client_ip=AI_TASK_CLIENT_IP, payload=payload)

    await _remember_own_pictures(hass, data, access_key, attachments)
    service_data = {"attachments": [{"media_content_id": getattr(item, "media_content_id", None)}
                                    for item in attachments]}
    if (refusal := media_read_refusal("ai_task", service_data, access_key, hass, data)) is not None:
        if refusal[1] == "denied":
            audit("denied", "picture_not_readable")
            raise _PictureRefusal("The access key can't read one of the attached pictures. Attach a camera or "
                                  "image it may read, with Camera image read allowed.", "denied")
        audit("invalid_request", "picture_source")
        raise _PictureRefusal("Attach a camera or image entity, given as media-source://camera/<entity_id> or "
                              "media-source://image/<entity_id>.", "invalid_request")
    try:
        images = await hass.async_add_executor_job(_read_pictures, list(attachments))
    except HomeAssistantError as err:
        audit("invalid_request", "picture_unreadable")
        raise _PictureRefusal(str(err), "invalid_request") from err
    if method == _DATA_PICTURES_AUDIT_METHOD:
        # A data task has no row of its own; an image task's row names its pictures.
        audit("allowed")
    else:
        record_current("pictures_sent", {"entity_ids": sources})
    return images


def _selector_json_schema(value: Any) -> dict[str, Any]:
    """Convert a Home Assistant selector validator to a JSON Schema fragment."""
    selector_type = getattr(value, "selector_type", None)
    config = getattr(value, "config", None)
    if not isinstance(selector_type, str) or not isinstance(config, dict):
        return {}

    def maybe_multiple(item: dict[str, Any]) -> dict[str, Any]:
        if config.get("multiple"):
            return {"type": "array", "items": item}
        return item

    if selector_type == "boolean":
        return {"type": "boolean"}
    if selector_type == "number":
        schema: dict[str, Any] = {"type": "number"}
        if "min" in config:
            schema["minimum"] = config["min"]
        if "max" in config:
            schema["maximum"] = config["max"]
        if config.get("step") not in (None, "any"):
            schema["multipleOf"] = config["step"]
        return schema
    if selector_type == "color_temp":
        schema = {"type": "integer"}
        minimum = config.get("min", config.get("min_mireds"))
        maximum = config.get("max", config.get("max_mireds"))
        if minimum is not None:
            schema["minimum"] = minimum
        if maximum is not None:
            schema["maximum"] = maximum
        return schema
    if selector_type == "select":
        item: dict[str, Any] = {"type": "string"}
        if not config.get("custom_value"):
            options = config.get("options", [])
            enum = [
                option if isinstance(option, str) else option.get("value")
                for option in options
            ]
            if enum and all(option is not None for option in enum):
                item["enum"] = enum
        return maybe_multiple(item)
    if selector_type == "color_rgb":
        return {
            "type": "array",
            "items": {"type": "integer", "minimum": 0, "maximum": 255},
            "minItems": 3,
            "maxItems": 3,
        }
    if selector_type == "location":
        return {
            "type": "object",
            "properties": {
                "latitude": {"type": "number"},
                "longitude": {"type": "number"},
                "radius": {"type": "number"},
            },
            "required": ["latitude", "longitude"],
            "additionalProperties": False,
        }
    if selector_type == "duration":
        return {
            "type": "object",
            "properties": {
                unit: {"type": "number"}
                for unit in ("days", "hours", "minutes", "seconds", "milliseconds")
            },
            "additionalProperties": False,
        }
    if selector_type == "object" and isinstance(config.get("fields"), dict):
        properties: dict[str, Any] = {}
        required: list[str] = []
        for name, field in config["fields"].items():
            if not isinstance(field, dict):
                continue
            properties[name] = _selector_json_schema(field.get("selector"))
            if isinstance(field.get("label"), str):
                properties[name]["description"] = field["label"]
            if field.get("required"):
                required.append(name)
        object_schema: dict[str, Any] = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        if required:
            object_schema["required"] = required
        return maybe_multiple(object_schema)
    if selector_type in {"action", "condition", "trigger"}:
        return {"type": "array", "items": {"type": "object"}}
    if selector_type in {"media", "numeric_threshold", "target"}:
        return maybe_multiple({"type": "object"})

    string_selectors = {
        "addon",
        "app",
        "area",
        "assist_pipeline",
        "attribute",
        "automation_behavior",
        "backup_location",
        "config_entry",
        "conversation_agent",
        "country",
        "date",
        "datetime",
        "device",
        "entity",
        "file",
        "floor",
        "icon",
        "label",
        "language",
        "qr_code",
        "serial_port",
        "state",
        "statistic",
        "template",
        "text",
        "theme",
        "time",
    }
    if selector_type in string_selectors:
        return maybe_multiple({"type": "string"})

    # Future selectors should not make an otherwise usable structure fail.
    return {}


def _selector_structure_to_json(structure: Any) -> dict[str, Any] | None:
    """Convert HA's selector-backed top-level AI Task structure, if present."""
    raw = getattr(structure, "schema", structure)
    if not isinstance(raw, dict) or not any(
        isinstance(getattr(value, "selector_type", None), str) for value in raw.values()
    ):
        return None

    properties: dict[str, Any] = {}
    required: list[str] = []
    engine = schema_engine(structure) if hasattr(structure, "schema") else schema_engine()
    for key, value in raw.items():
        name = key.schema if isinstance(key, engine.Marker) else key
        if not isinstance(name, str):
            raise TypeError("AI Task structure field names must be strings")
        field_schema = _selector_json_schema(value)
        description = getattr(key, "description", None)
        if isinstance(description, str) and description:
            field_schema["description"] = description
        properties[name] = field_schema
        if isinstance(key, engine.Required):
            required.append(name)

    result: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        result["required"] = required
    return result


def _structure_to_json(structure: Any) -> dict | None:
    """Convert a task's native structure schema to JSON Schema, or None."""
    if structure is None:
        return None
    try:
        if selector_schema := _selector_structure_to_json(structure):
            return selector_schema
        return schema_engine(structure).to_openapi(structure)
    except Exception as err:  # unavailable/unconvertible schema
        raise HomeAssistantError(
            "This task's structured output is not supported by Phoenix MCP Data Generation."
        ) from err


def _parse_structured(text: str, structure: Any) -> Any:
    """Parse the model's final text as JSON and hold it to the requested structure.

    Tolerates code fences. A missing field, wrong type or non-finite number fails the task.
    Returns the value as written, as coercion would turn 95 into 95.0.
    """
    body = text.strip()
    if body.startswith("```"):
        # Strip a leading ```json / ``` fence and its closing ```.
        body = body.split("\n", 1)[1] if "\n" in body else ""
        if body.rstrip().endswith("```"):
            body = body.rstrip()[:-3]
    try:
        # HA's parser, unlike json.loads, refuses NaN and Infinity.
        parsed = json_loads(body.strip())
    except ValueError as err:
        _LOGGER.error("Phoenix MCP Data Generation: could not parse structured output: %s", _scrub_log_text(str(err)))
        raise HomeAssistantError(
            "Phoenix MCP Data Generation did not return valid JSON for the requested structure."
        ) from err
    if not callable(structure):
        return parsed
    try:
        structure(parsed)
    except schema_engine(structure).Invalid as err:
        _LOGGER.error("Phoenix MCP Data Generation: structured output does not match the structure: %s",
                      _scrub_log_text(str(err)))
        raise HomeAssistantError(
            f"Phoenix MCP Data Generation's output did not match the requested structure: {err}"
        ) from err
    return parsed


from .conversation_log import record_current, record_later, recorded_turn, record_identity


def _task_user_id() -> str | None:
    """Return the user this task runs for, from its chat session, or None."""
    user_id = getattr(chat_session.current_session.get(), "user_id", None)
    return user_id if isinstance(user_id, str) else None


@acting_model_scope
@recorded_turn("ai_task", "instructions")
async def async_generate_ai_task_data(
    hass: HomeAssistant, data: Any, instructions: str, structure: Any,
    *, user_id: str | None = None, entity_id: str | None = None, attachments: list[Any] | None = None,
) -> Any:
    """Intersect the bound key with the requesting user; a task with none keeps household scope.

    A known user without Control on ``entity_id`` gets Unauthorized, as Core gives a call naming the
    entity, so the default route spends the provider only for users who may use this entity.
    """

    try:
        async with household_scope(hass, user_id=user_id) as authority:
            if entity_id and not authority.entity_access(entity_id)[1]:
                raise Unauthorized(user_id=user_id, entity_id=entity_id, permission=POLICY_CONTROL)
            return await _async_generate_ai_task_data(hass, data, instructions, structure, attachments,
                                                      entity_id=entity_id)
    except AuthorityChangedError as err:
        raise HomeAssistantError("The task's authority changed; check any earlier actions.") from err


async def _async_generate_ai_task_data(
    hass: HomeAssistant, data: Any, instructions: str, structure: Any, attachments: list[Any] | None = None,
    *, entity_id: str | None = None,
) -> Any:
    """Run the gated data generation loop and return a string or parsed JSON value.

    Raises HomeAssistantError for any not-ready or generation failure, and for pictures the model
    is not confirmed to see or the key may not read.
    """

    settings = data.store.get_settings()
    if not data.ready or data.shutting_down or settings.kill_switch:
        raise HomeAssistantError("Phoenix MCP Data Generation is currently unavailable.")
    if not _is_fully_configured(settings):
        raise HomeAssistantError("Phoenix MCP Data Generation is not fully configured.")

    access_key = _current_dispatch_access_key(data, settings.ai_task_access_key_id)
    if access_key is None:
        raise HomeAssistantError("Phoenix MCP Data Generation's access key is no longer available.")

    store = await _get_secret_store(hass)
    cfg = store.resolve(settings.ai_task_provider_id, settings.ai_task_model or None)
    if cfg is None or not cfg.model:
        raise HomeAssistantError("Phoenix MCP Data Generation is not fully configured.")

    record_identity(access_key=access_key, config=cfg)
    note_acting_model(cfg)
    if attachments and cfg.vision is not True:
        raise HomeAssistantError("Phoenix MCP Data Generation's model isn't known to see pictures.")
    images = await _task_pictures(hass, data, access_key, attachments, entity_id=entity_id,
                                  method=_DATA_PICTURES_AUDIT_METHOD)

    structure_json = _structure_to_json(structure)
    provider = build_provider(cfg)
    session = async_get_clientsession(hass)
    key_id = access_key.id
    account = settings.ai_task_provider_id
    account_snapshot = deepcopy(store.get(account))

    def account_current() -> bool:
        # Deleting or editing the provider account (a leaked key, a runaway bill) stops the task.
        return store.get(account) == account_snapshot

    def still_bound() -> bool:
        # The binding is the grant: switching the entity off or rebinding it stops this key.
        current = data.store.get_settings()
        return bool(current.ai_task_enabled and current.ai_task_access_key_id == key_id)

    try:
        text = await async_run_ai_task(
            hass, data, access_key, provider, session, _base_url(hass), instructions,
            structure_json=structure_json,
            max_iterations=data.store.get_settings().agentcli_max_iterations,
            still_bound=still_bound, account_current=account_current, images=images,
        )
    except AiTaskError as err:
        raise HomeAssistantError(f"Phoenix MCP Data Generation could not complete the task: {err}") from err

    if structure_json is None:
        return text
    return _parse_structured(text, structure)


def _image_record(image: Any, _arguments: Any) -> str:
    """What the Conversation Log keeps of a picture: its type and size, never its bytes."""
    size = f"{image.width}x{image.height}, " if image.width and image.height else ""
    return f"[picture: {image.mime_type}, {size}{len(image.data)} bytes]"


def _saved_picture_name(folder: Path, size: int, digest: bytes, since: float) -> str | None:
    """The file in ``folder`` written since ``since`` with exactly these bytes, or None. Executor only."""
    try:
        entries = list(folder.iterdir())
    except OSError:
        return None
    for path in entries:
        try:
            info = path.stat()
            if (path.is_file() and info.st_size == size and info.st_mtime >= since
                    and hashlib.sha256(path.read_bytes()).digest() == digest):
                return path.name
        except OSError:
            continue
    return None


async def _link_saved_picture(hass: HomeAssistant, record: Any, picture: bytes, since: float) -> None:
    """Record the media ID of the file Home Assistant saves this picture as, once it appears.

    Home Assistant names and writes the file after the entity returns, so Phoenix matches its
    bytes for a few seconds. Finding none records nothing; the picture itself is never stored.
    """
    try:
        require_component(hass, "ai_task")
        # Local: optional component, confirmed loaded above.
        from homeassistant.components.ai_task.const import IMAGE_DIR
        from homeassistant.components.ai_task.media_source import async_get_media_source
        folder = Path((await async_get_media_source(hass)).media_dirs[IMAGE_DIR])
    except Exception:  # an install without a media folder, or a changed Home Assistant
        return
    digest = hashlib.sha256(picture).digest()
    for _ in range(_SAVED_PICTURE_POLLS):
        await asyncio.sleep(_SAVED_PICTURE_POLL_SECONDS)
        name = await hass.async_add_executor_job(_saved_picture_name, folder, len(picture), digest, since)
        if name is not None:
            await record("picture_saved", {"media_content_id": f"media-source://ai_task/{IMAGE_DIR}/{name}"})
            return


@acting_model_scope
@recorded_turn("ai_image", "instructions", transform=_image_record)
async def async_generate_ai_image(
    hass: HomeAssistant, data: Any, instructions: str, attachments: list[Any] | None,
    *, entity_id: str, user_id: str | None = None,
) -> GeneratedImage:
    """Make one picture under the bound key, or raise HomeAssistantError with the reason.

    A known user without Control on ``entity_id`` gets Unauthorized, as Core gives a call naming
    the entity. Every return or refusal leaves one audit row naming the key, never the prompt.
    """
    bound_key_id = data.store.get_settings().ai_image_access_key_id
    bound_key = data.store.get_access_key_by_id(bound_key_id) if bound_key_id else None
    request_id = generate_request_id()
    # The audit row and the conversation share the ID, so the audit log can open the conversation.
    record_identity(request_id=request_id)

    sources = _picture_sources(attachments)

    def audit(outcome: Outcome, code: str | None = None) -> None:
        payload: dict[str, Any] | None = {"reason": code} if code else None
        if sources:
            payload = {**(payload or {}), "entity_ids": sources}
        if bound_key is not None:
            log_request(data, bound_key, request_id=request_id, method=_IMAGE_AUDIT_METHOD, resource=entity_id,
                        outcome=outcome, client_ip=AI_TASK_CLIENT_IP, payload=payload)
            return
        data.audit.record(request_id=request_id, access_key_id=bound_key_id or "", access_key_name="",
                          method=_IMAGE_AUDIT_METHOD, resource=entity_id, outcome=outcome,
                          client_ip=AI_TASK_CLIENT_IP, settings=data.store.get_settings(), payload=payload)

    try:
        async with household_scope(hass, user_id=user_id) as authority:
            if not authority.entity_access(entity_id)[1]:
                raise Unauthorized(user_id=user_id, entity_id=entity_id, permission=POLICY_CONTROL)
            image = await _async_generate_ai_image(hass, data, instructions, attachments, entity_id=entity_id)
    except asyncio.CancelledError:
        audit("cancelled")
        raise
    except Unauthorized:
        audit("denied", "not_authorized")
        raise
    except AuthorityChangedError as err:
        audit("denied", "authority_unavailable")
        raise HomeAssistantError("The task's authority changed while the picture was made.") from err
    except _PictureRefusal:
        raise  # its own row already names the refused pictures
    except HomeAssistantError:
        audit("invalid_request", "failed")
        raise
    audit("allowed")
    if (record := record_later()) is not None:
        hass.async_create_background_task(
            _link_saved_picture(hass, record, image.data, time.time() - 5), "phoenix_mcp saved picture link")
    return image


async def _async_generate_ai_image(
    hass: HomeAssistant, data: Any, instructions: str, attachments: list[Any] | None, *, entity_id: str,
) -> GeneratedImage:
    settings = data.store.get_settings()
    if not data.ready or data.shutting_down or settings.kill_switch:
        raise HomeAssistantError("Phoenix MCP Image Generation is currently unavailable.")
    if not _image_configured(settings):
        raise HomeAssistantError("Phoenix MCP Image Generation is not fully configured.")
    access_key = _current_dispatch_access_key(data, settings.ai_image_access_key_id)
    if access_key is None:
        raise HomeAssistantError("Phoenix MCP Image Generation's access key is no longer available.")
    store = await _get_secret_store(hass)
    account = settings.ai_image_provider_id
    cfg = store.resolve(account, settings.ai_image_model or None)
    if cfg is None or not cfg.model or not image_generation_supported(cfg.kind, cfg.endpoint_id):
        raise HomeAssistantError("Phoenix MCP Image Generation is not fully configured.")
    record_identity(access_key=access_key, config=cfg)
    note_acting_model(cfg)
    if attachments and not image_attachments_supported(cfg.kind):
        raise HomeAssistantError("Phoenix MCP Image Generation's provider can't take source pictures.")
    images = await _task_pictures(hass, data, access_key, attachments, entity_id=entity_id,
                                  method=_IMAGE_AUDIT_METHOD)
    try:
        image = await async_generate_image(async_get_clientsession(hass), cfg, instructions, images)
    except ImageGenerationError as err:
        raise HomeAssistantError(f"Phoenix MCP Image Generation could not make the picture: {err}") from err
    # The binding is the grant: a key revoked, an entity turned off or an account edited while the
    # provider worked returns nothing it made.
    current = data.store.get_settings()
    if (current.kill_switch or not _image_configured(current)
            or current.ai_image_access_key_id != access_key.id
            or _current_dispatch_access_key(data, access_key.id) is None
            or store.resolve(account, current.ai_image_model or None) != cfg):
        raise AuthorityChangedError()
    if image.revised_prompt:
        record_current("revised_prompt", {"text": image.revised_prompt})
    data.generated_image_digests[access_key.id] = [
        *data.generated_image_digests.get(access_key.id, []), hashlib.sha256(image.data).digest(),
    ][-AI_TASK_GENERATED_IMAGES_KEPT:]
    return image


if _AI_TASK_AVAILABLE:

    class PhoenixAITaskEntity(_ai_task.AITaskEntity):
        """A data generation entity that runs Phoenix MCP's scoped model loop for one bound access key."""

        _attr_name = "Phoenix MCP Data Generation"

        @property
        def supported_features(self) -> Any:
            """Data generation, and pictures while the chosen model is confirmed to see them."""
            features = _ai_task.AITaskEntityFeature.GENERATE_DATA
            if self.hass is not None and _data_sees_pictures(self.hass):
                features |= _ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
            return features

        def __init__(self, hass: HomeAssistant, entry: Any) -> None:
            self.hass = hass
            self._attr_unique_id = f"{entry.entry_id}_ai_task"

        @property
        def available(self) -> bool:
            """Return True once ready, fully configured and not kill-switched.

            The kill switch leaves the entity present but unavailable, so it recovers without
            churn.
            """
            data = self.hass.data.get(DOMAIN)
            if data is None or not data.ready or data.shutting_down:
                return False
            settings = data.store.get_settings()
            return _is_fully_configured(settings) and not settings.kill_switch

        async def _async_generate_data(self, task: Any, chat_log: Any) -> Any:
            """Generate data for one ai_task.generate_data call."""
            data = self.hass.data.get(DOMAIN)
            if data is None:
                raise HomeAssistantError("Phoenix MCP is not set up.")
            result = await async_generate_ai_task_data(
                self.hass, data, task.instructions, task.structure, user_id=_task_user_id(),
                entity_id=self.entity_id, attachments=task.attachments,
            )
            return _ai_task.GenDataTaskResult(
                conversation_id=chat_log.conversation_id,
                data=result,
            )

    class PhoenixImageEntity(_ai_task.AITaskEntity):
        """Answers ``ai_task.generate_image`` through the bound account's image API."""

        _attr_name = "Phoenix MCP Image Generation"

        def __init__(self, hass: HomeAssistant, entry: Any) -> None:
            self.hass = hass
            self._attr_unique_id = f"{entry.entry_id}_{_IMAGE_SUFFIX}"

        @property
        def supported_features(self) -> Any:
            """Image generation, and source pictures where the account's image API takes them."""
            features = _ai_task.AITaskEntityFeature.GENERATE_IMAGE
            if self.hass is not None and _image_takes_pictures(self.hass):
                features |= _ai_task.AITaskEntityFeature.SUPPORT_ATTACHMENTS
            return features

        @property
        def available(self) -> bool:
            """Return True once ready, fully configured, not kill-switched and its key current."""
            data = self.hass.data.get(DOMAIN)
            if data is None or not data.ready or data.shutting_down:
                return False
            settings = data.store.get_settings()
            return (_image_configured(settings) and not settings.kill_switch
                    and _current_dispatch_access_key(data, settings.ai_image_access_key_id) is not None)

        async def _async_generate_image(self, task: Any, chat_log: Any) -> Any:
            """Make one picture for one ai_task.generate_image call."""
            data = self.hass.data.get(DOMAIN)
            if data is None:
                raise HomeAssistantError("Phoenix MCP is not set up.")
            image = await async_generate_ai_image(self.hass, data, task.instructions, task.attachments,
                                                  entity_id=self.entity_id, user_id=_task_user_id())
            return _ai_task.GenImageTaskResult(
                image_data=image.data, conversation_id=chat_log.conversation_id, mime_type=image.mime_type,
                width=image.width, height=image.height, model=_image_model(data),
                revised_prompt=image.revised_prompt,
            )

else:  # pragma: no cover - camera requirement not installed
    PhoenixAITaskEntity = None  # type: ignore[assignment,misc]
    PhoenixImageEntity = None  # type: ignore[assignment,misc]


def _image_model(data: Any) -> str | None:
    return data.store.get_settings().ai_image_model


def _evaluation_answer(answer: dict) -> Any:
    """Build HA's answer from the fields decision_evaluation returns."""
    if answer["type"] == "noul":
        return _ai_task.NoulAnswer(noul=answer["noul"])
    if answer["type"] == "score":
        return _ai_task.ScoreAnswer(score=answer["score"], probabilities=answer["probabilities"])
    return _ai_task.ChoiceAnswer(choice=answer["choice"], probabilities=answer["probabilities"])


if _AI_TASK_AVAILABLE:

    class PhoenixEvaluationEntity(_ai_task.AITaskEntity):
        """Answers ``ai_task.evaluate`` through the decision provider, for one bound access key."""

        # Evaluation only, so Home Assistant itself refuses attachments here.
        _attr_supported_features = _ai_task.AITaskEntityFeature.EVALUATE
        _attr_name = "Phoenix MCP Decisions"

        def __init__(self, hass: HomeAssistant, entry: Any) -> None:
            self.hass = hass
            self._attr_unique_id = f"{entry.entry_id}_{_EVALUATE_SUFFIX}"

        @property
        def extra_state_attributes(self) -> dict[str, Any] | None:
            """The model that answered the last evaluation, which a followed alias can move."""
            data = self.hass.data.get(DOMAIN)
            model = getattr(data, "decision_evaluation_model", None)
            return {"answering_model": model} if model else None

        @property
        def available(self) -> bool:
            """Return True while configured, with its account loaded and its key current."""
            data = self.hass.data.get(DOMAIN)
            if data is None:
                return False
            settings = data.store.get_settings()
            return (decisions_configured(settings)
                    and _current_dispatch_access_key(data, settings.ai_task_decisions_access_key_id) is not None
                    and loaded_decision_account(self.hass, settings.decision_provider_id) is not None)

        async def _async_evaluate(self, task: Any) -> Any:
            """Answer one ai_task.evaluate call."""
            data = self.hass.data.get(DOMAIN)
            if data is None:
                raise HomeAssistantError("Phoenix MCP is not set up.")
            answers = await async_evaluate(self.hass, data, task.name, task.questions, task.state,
                                           entity_id=self.entity_id, user_id=_task_user_id())
            # Home Assistant writes the state before the answer; this shows the model that gave it.
            self.async_write_ha_state()
            return _ai_task.EvaluationTaskResult(
                answers={name: _evaluation_answer(answer) for name, answer in answers.items()})

else:
    PhoenixEvaluationEntity = None  # type: ignore[assignment,misc]


async def async_setup_entry(hass: HomeAssistant, config_entry, async_add_entities) -> None:
    """Set up Phoenix MCP's AI Task platform.

    The entity exists only while the config is complete; a sync closure on PhoenixData adds or
    removes it live.
    """
    if not _AI_TASK_AVAILABLE:
        return
    data = hass.data.get(DOMAIN)
    if data is None:
        return

    @callback
    def _sync() -> None:
        async_sync_ai_task(hass, config_entry, data, async_add_entities)

    data.async_sync_ai_task = _sync
    _sync()  # add the entity now if already fully configured
    # A model's vision result or an account edit changes which features an entity offers.
    config_entry.async_on_unload((await _get_secret_store(hass)).async_add_listener(_sync))


class _EntitySpec(NamedTuple):
    """One optional entity: its registry suffix, PhoenixData slot and HA default."""

    suffix: str
    attr: str
    pref: str
    should_exist: Callable[[Any], bool]
    factory: Callable[[HomeAssistant, Any], Any]


_ENTITY_SPECS = (
    _EntitySpec(_GENERATE_SUFFIX, "ai_task_entity", "gen_data_entity_id", _is_fully_configured,
                lambda hass, entry: PhoenixAITaskEntity(hass, entry)),
    _EntitySpec(_EVALUATE_SUFFIX, "ai_evaluate_entity", "evaluate_entity_id",
                lambda settings: _AI_TASK_AVAILABLE and decisions_configured(settings),
                lambda hass, entry: PhoenixEvaluationEntity(hass, entry)),
    _EntitySpec(_IMAGE_SUFFIX, "ai_image_entity", "gen_image_entity_id", _image_configured,
                lambda hass, entry: PhoenixImageEntity(hass, entry)),
)


async def async_refresh_ai_task(hass: HomeAssistant, data: Any) -> None:
    """Publish availability once startup is ready; Decisions reads an account loaded on first use."""
    if data.store.get_settings().ai_task_decisions_enabled:
        await _get_secret_store(hass)
    data.async_sync_ai_task()


@callback
def async_sync_ai_task(hass: HomeAssistant, entry, data, async_add_entities) -> None:
    """Add or remove each AI Task entity to match current settings.

    The kill switch does not remove one. Removal drops the registry entry, and with it the
    live entity and picker choice. A runtime that has unloaded touches nothing: its platform is gone,
    and the entity it would add keeps the next runtime from adding its own.
    """
    if not _AI_TASK_AVAILABLE or data.shutting_down or hass.data.get(DOMAIN) is not data:
        return
    for spec in _ENTITY_SPECS:
        _sync_entity(hass, entry, data, async_add_entities, spec)


def _sync_entity(hass: HomeAssistant, entry, data, async_add_entities, spec: _EntitySpec) -> None:
    # Platform forwarding runs before Phoenix publishes its final ready flag, so
    # existence depends only on persisted configuration; ``available`` independently
    # keeps the entity unusable until startup is complete. Gating existence on
    # data.ready would skip registration on every HA restart and leave the restored
    # registry entity unavailable until a settings toggle re-synced it.
    should_exist = spec.should_exist(data.store.get_settings())
    unique_id = f"{entry.entry_id}_{spec.suffix}"

    if should_exist:
        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id("ai_task", DOMAIN, unique_id)
        registered = registry.async_get(entity_id) if entity_id is not None else None
        if registered is not None and registered.disabled:
            setattr(data, spec.attr, None)
            return

    if should_exist and getattr(data, spec.attr) is None:
        entity = spec.factory(hass, entry)
        setattr(data, spec.attr, entity)
        async_add_entities([entity])
    elif should_exist:
        # HA's AI Task entity does not poll. Refresh the published availability
        # after startup and settings changes without replacing the live entity.
        entity = getattr(data, spec.attr)
        if entity.entity_id is not None:
            if entity.hass is None or entity.platform is None:
                # HA can assign an ID and then abort platform registration.
                setattr(data, spec.attr, None)
            else:
                entity.async_write_ha_state()
    elif not should_exist:
        setattr(data, spec.attr, None)
        # Remove any registry entry for our unique_id: a tracked entity, or a leftover
        # from a run where config changed while HA was down.
        registry = er.async_get(hass)
        entity_id = registry.async_get_entity_id("ai_task", DOMAIN, unique_id)
        if entity_id is not None:
            # If this entity was HA's default, clear that first so no dangling default
            # is left (disable, revoke, provider delete and wipe all route through
            # here; integration removal clears it itself). A leftover after a Home
            # Assistant downgrade names a preference that release does not have.
            prefs = _ai_task_preferences(hass)
            if prefs is not None and getattr(prefs, spec.pref, None) == entity_id:
                prefs.async_set_preferences(**{spec.pref: None})
            registry.async_remove(entity_id)
