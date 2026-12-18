"""Capability probes for a configured model."""

from __future__ import annotations

import base64
import logging
import random
import re
import struct
from typing import Any
import zlib

from aiohttp import ClientSession

from .accounts import ProviderConfig
from .base import _IMAGE_REFUSAL, _REFUSAL_STATUSES
from .factory import build_provider
from .provider_openai import local_thinking_off
from ..provider_constants import (
    AGENT_CHAT_EFFORT_LEVEL_ORDER, AGENT_CHAT_INFRON_EFFORT_LEVELS, AGENT_CHAT_PROBE_MAX_CALLS,
    AGENT_CHAT_LOCAL_THINKING_OFF_METHODS, AGENT_CHAT_PROBE_SENTINEL,
)


_LOGGER = logging.getLogger(__name__)


def _effort_probe_body(kind: str, level: str) -> dict | None:
    """The request fragment that carries an effort level for this backend, or None if it has none.

    Aggregators are probed, since a probe covers the one selected model. DeepSeek's and Z.ai's
    fragments carry the thinking toggle too, because they read effort only with thinking on.
    """
    # Probing the level alone on those two would test nothing and answer 200 for every value.
    if kind == "claude":
        return {"output_config": {"effort": level}}
    if kind == "minimax":
        # Only MiniMax-M3.1-Flash and M4 read the effort; it documents a 400 for an
        # unknown level, so the two-stage probe is meaningful there.
        return {"thinking": {"type": "adaptive"}, "output_config": {"effort": level}}
    if kind in ("deepseek", "zai"):
        return {"thinking": {"type": "enabled"}, "reasoning_effort": level}
    if kind == "infron":
        # The nested object carries every level, including max.
        return {"reasoning": {"effort": level}}
    # OpenRouter's catalogue and Ollama's /api/show declare each model's levels, and a walk would
    # overwrite them: OpenRouter maps an unsupported level to the nearest one, and Ollama accepts
    # every alias on a model without metadata, so both answer 200 to levels the model lacks.
    if kind in (
        "chatgpt", "grok", "gemini", "kimi", "meta", "mistral",
        "nvidia", "opencode", "tencent", "groq", "together", "cerebras",
        "fireworks", "azure", "bedrock",
    ):
        return {"reasoning_effort": level}
    return None


# Six colours every vision model names the same way. The check paints three of
# them, in a random order, as vertical stripes.
_PROBE_COLOURS: dict[str, tuple[int, int, int]] = {
    "red": (220, 30, 30), "green": (30, 160, 60), "blue": (30, 70, 210),
    "yellow": (240, 210, 30), "black": (15, 15, 15), "white": (250, 250, 250),
}
_PROBE_COLOUR_WORD = re.compile(r"\b(" + "|".join(_PROBE_COLOURS) + r")\b")
# Stops at the next opening tag, so a reply of unclosed tags costs one pass, not one per tag.
_PROBE_THINKING = re.compile(r"(?is)<think>(?:(?!<think>).)*?</think>")
_PROBE_IMAGE_QUESTION = (
    "This image has three vertical stripes. Name their colors from left to right, using only these words: "
    + ", ".join(_PROBE_COLOURS) + ". Reply with just the three words, separated by commas."
)


def _probe_stripes() -> list[str]:
    return random.SystemRandom().sample(list(_PROBE_COLOURS), 3)


def _stripe_png(stripes: list[str], width: int = 240, height: int = 80) -> str:
    """A base64 PNG of equal vertical stripes, built without an imaging library."""
    row = b"\0" + b"".join(bytes(_PROBE_COLOURS[colour]) * (width // len(stripes)) for colour in stripes)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", width // len(stripes) * len(stripes), height, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b""))
    return base64.b64encode(png).decode()


async def async_probe_vision(session: ClientSession, cfg: ProviderConfig) -> bool | None:
    """Whether the selected model can read an image, established by showing it one.

    True when the colours are named in order; False for a wrong answer or a refused image; None for
    no usable answer, which establishes nothing and must not be recorded.
    """
    # Some providers accept image parts but drop them before the model, and no status code reveals
    # that. So the check asks what only sight can answer: three stripe colours in a random order,
    # which a text-only model guesses right about once in 120 tries. No usable answer covers an
    # unreachable host, a rate limit, an outage, or an empty reply from a model that spent its
    # output on reasoning.
    stripes = _probe_stripes()
    status, text = await build_provider(cfg).probe_image(session, _stripe_png(stripes), _PROBE_IMAGE_QUESTION)
    _LOGGER.debug("Image check for %s %s answered %s with %d characters", cfg.kind, cfg.model, status, len(text))
    if status in _REFUSAL_STATUSES and _IMAGE_REFUSAL.search(text.lower()):
        return False
    if status != 200:
        return None
    reply = _PROBE_THINKING.sub("", text).strip().lower()
    if not reply:
        return None
    return _PROBE_COLOUR_WORD.findall(reply)[:3] == stripes


async def _observed_effort_levels(provider: Any, session: ClientSession) -> tuple[list[str], int]:
    """Infron's levels if this model visibly reasons, without "none" if it cannot stop; and the calls made."""
    _status, reasons = await provider.probe_reasoning(session, "low")
    if not reasons:
        return [], 1
    status, still = await provider.probe_reasoning(session, "none")
    stops = status == 200 and not still
    return [level for level in AGENT_CHAT_INFRON_EFFORT_LEVELS if stops or level != "none"], 2


async def _local_thinking(provider: Any, session: ClientSession) -> tuple[dict, int]:
    """How a local model's thinking is switched, from what it does; and the calls made.

    A local server may accept any value without reading it, so only the model's behaviour counts: it
    must think when nothing is sent, then stop under an off method. A model that thinks and stops under
    none is stored as unable to stop; one that does not visibly think establishes nothing.
    """
    status, reasons = await provider.probe_thinking(session, {})
    if status != 200 or not reasons:
        return {}, 1
    calls = 1
    for method in AGENT_CHAT_LOCAL_THINKING_OFF_METHODS:
        status, still = await provider.probe_thinking(session, local_thinking_off(method))
        calls += 1
        if status == 200 and not still:
            return {"thinking": True, "effort": False, "thinking_off": method}, calls
    return {"thinking": True, "thinking_off": ""}, calls


def _distinct_levels(cfg: Any, levels: list[str]) -> list[str]:
    """Accepted levels the model really runs differently: Gemini 4 answers Minimal as Low."""
    if cfg.kind == "gemini" and re.match(r"gemini-[4-9]", str(cfg.model or "")):
        return [level for level in levels if level != "minimal"]
    return levels


async def _probe_effort_level(
    provider: Any, session: ClientSession, cfg: ProviderConfig, level: str, body: dict,
) -> tuple[bool | None, int]:
    """Whether the model takes this level, None when no answer settles it, and the calls made.

    A refusal is the answer "no", and OpenAI's must name the effort, as its one-token requests can
    also be refused for the allowance. Anything else (rate limit, outage, timeout) is asked once more.
    """
    calls = 0
    for _attempt in range(2):
        status = await provider.probe_option(session, body)
        calls += 1
        detail = str(getattr(provider, "probe_error", "") or "")
        _LOGGER.debug("Effort check for %s %s at %s answered %s %s", cfg.kind, cfg.model, level, status, detail)
        if status == 200:
            return True, calls
        if status in _REFUSAL_STATUSES:
            named = re.search(rf"effort|reasoning|[\"'`]{level}[\"'`]", detail, re.I)
            return (False if cfg.kind != "chatgpt" or named else None), calls
    return None, calls


async def async_probe_capabilities(
    session: ClientSession, cfg: ProviderConfig, declared: dict | None = None,
) -> tuple[dict, int, bool]:
    """What this model's API actually accepts, established by asking it.

    Returns (capabilities, calls_made, answered). A value not established is omitted, never guessed.
    `answered` is False when the control request did not answer 200. `declared` is what the server
    already said about the model; a local model's thinking is probed only when it said nothing.
    """
    # A key with no credit, a revoked key, a refused model or an unreachable host answers every
    # question alike, which must not read as a provider that does not validate its options. The
    # order is the whole method. A control with no option must answer 200 first, or a model refused
    # outright would read as refused options. A deliberately invalid effort must then answer 400,
    # proving the server validates the field. Only then does a 200 on a real level mean anything,
    # since a server that ignores unknown parameters answers 200 to every level.
    provider = build_provider(cfg)
    caps: dict = {}
    calls = 1
    status = await provider.probe_option(session, {})
    if status is None:
        # A cold model, or a cross-Region one, can take longer than one call's wait to answer first.
        # Loading it is not refused, so the control is asked once more.
        status = await provider.probe_option(session, {})
        calls += 1
    if status != 200:
        return caps, calls, False

    fragment = _effort_probe_body(cfg.kind, AGENT_CHAT_PROBE_SENTINEL)
    if cfg.kind == "local_openai" and "thinking" not in (declared or {}):
        found, used = await _local_thinking(provider, session)
        calls += used
        caps.update(found)
    elif cfg.kind == "infron":
        levels, used = await _observed_effort_levels(provider, session)
        calls += used
        if levels:
            caps["effort_levels"] = _distinct_levels(cfg, levels)
    elif fragment is not None:
        status = await provider.probe_option(session, fragment)
        calls += 1
        # Only a refusal (400 or 422) is evidence. Unreachable (None) says
        # nothing, and a 200 means the field is ignored or leniently defaulted,
        # which are indistinguishable and equally useless.
        if status in _REFUSAL_STATUSES:
            levels = []
            complete = True
            for level in AGENT_CHAT_EFFORT_LEVEL_ORDER:
                body = _effort_probe_body(cfg.kind, level)
                if body is None:
                    continue
                if calls >= AGENT_CHAT_PROBE_MAX_CALLS:
                    complete = False
                    break
                accepted, used = await _probe_effort_level(provider, session, cfg, level, body)
                calls += used
                if accepted:
                    levels.append(level)
                elif accepted is None:
                    complete = False
            # An empty result means every level was refused, which cannot be true of a working
            # model and means something else answered the calls. A level nothing settled leaves
            # the list unknown, and recording the rest would delete a documented control.
            if levels and complete:
                caps["effort_levels"] = _distinct_levels(cfg, levels)

    if calls < AGENT_CHAT_PROBE_MAX_CALLS:
        # Temperature is the mirror-image question: not "which values", but
        # "does this model refuse the field", which is what reasoning models do.
        # So here the 400 is the finding and a 200 records nothing, since an
        # accepted temperature may still be ignored.
        status = await provider.probe_option(session, {"temperature": 0.7})
        calls += 1
        if status in _REFUSAL_STATUSES:
            caps["temperature"] = False

    return caps, calls, True
