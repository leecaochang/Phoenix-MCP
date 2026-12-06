"""The human sentence in an AI provider's error body, made safe to show an administrator.

Shared by the Agent Chat provider clients and the decision provider, so both report a
refusal the same way. Nothing here reaches a model.
"""

from __future__ import annotations

import json
from typing import Any

from .conversation_log import clip_text, sanitized
from .provider_constants import AGENT_CHAT_PROVIDER_DETAIL_CHARS, AGENT_CHAT_PROVIDER_ERROR_BYTES


# Provider error bodies are JSON {"error": {"message", "type", "code"}} on both
# the Anthropic and OpenAI-compatible surfaces. Variants: Gemini wraps the
# envelope in a one-item list; some backends put a bare string under "error", or
# their code, type and message at the top level (xAI, Cerebras, Mistral); NVIDIA
# has used an RFC 7807 problem body with "detail"; Cloudflare's API answers with
# an "errors" list of {code, message}.
def error_envelope(text: str) -> dict | None:
    """The error body as a dict, unwrapping Gemini's one-item list; None if not JSON."""
    try:
        obj = json.loads((text or "").strip())
    except (ValueError, TypeError):
        return None
    if isinstance(obj, list) and len(obj) == 1:
        obj = obj[0]
    return obj if isinstance(obj, dict) else None


def detail_text(value: Any) -> str:
    """A validation detail as one sentence: a string, or a list of {msg, loc} items.

    Mistral and Fireworks answer HTTP 422 with FastAPI-style `detail` lists, which
    Mistral nests inside `message`.
    """
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return detail_text(value.get("detail"))
    if isinstance(value, list):
        parts = []
        for item in value[:5]:
            if isinstance(item, dict) and isinstance(item.get("msg"), str):
                loc = item.get("loc")
                field = ".".join(str(p) for p in loc if p != "body") if isinstance(loc, list) else ""
                parts.append(f"{field}: {item['msg']}" if field else item["msg"])
        return "; ".join(parts)
    return ""


def envelope_message(obj: dict | None) -> str:
    """The provider's human sentence from an error envelope, unclipped, or ""."""
    if obj is None:
        return ""
    err = obj.get("error")
    errors = obj.get("errors")
    listed = errors[0].get("message") if isinstance(errors, list) and errors and isinstance(errors[0], dict) else None
    for message in ((err.get("message") if isinstance(err, dict) else err), obj.get("message"), obj.get("detail"), listed):
        text = detail_text(message)
        if text:
            return text
    return ""


def provider_error_detail(text: str, api_key: str | None = None) -> str:
    """The provider's own error sentence for an administrator, or "".

    Only a JSON error envelope's message qualifies. It reaches the admin panel, the conversation log
    and the Home Assistant log, never a model, Voice or AI Task.
    """
    # Key formats differ by provider, so the configured key is removed verbatim first. Scrubbing as
    # conversation-log text then redacts a key, bearer token or address a provider echoes, before
    # the sentence is clipped, so a credential across the cut is already gone. The body is read
    # bounded, and a longer message is cut at a word before it is scanned.
    message = envelope_message(error_envelope(text))
    if not message:
        return ""
    if api_key:
        message = message.replace(api_key, "<redacted>")
    try:
        clean = sanitized(" ".join(message.split()), max_bytes=16 * AGENT_CHAT_PROVIDER_ERROR_BYTES, hide_ip=True,
                          text_chars=AGENT_CHAT_PROVIDER_ERROR_BYTES)
    except ValueError:
        return ""
    return clip_text(" ".join(str(clean).split()), AGENT_CHAT_PROVIDER_DETAIL_CHARS)
