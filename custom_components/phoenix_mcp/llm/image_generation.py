"""Image generation through a provider account's own image API, for ai_task.generate_image.

One request per task, never retried, since each generation is billed. OpenAI's GPT Image models and
xAI take the OpenAI-shaped ``/images`` endpoints, OpenAI's chat models the Responses API's hosted
image tool, OpenRouter its ``/images`` API, and Gemini its native ``generateContent``. Source pictures go as base64 data. The reply is read under a byte cap, and
the picture's type and size come from its own header, never from what the provider declares.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
from dataclasses import dataclass
import json
import re
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..picture_header import image_kind_and_size
from ..provider_constants import (
    AGENT_CHAT_MAX_CATALOG_MODELS, AGENT_CHAT_MAX_MODEL_ID_LENGTH, AGENT_CHAT_PROVIDER_DETAIL_CHARS,
    IMAGE_GENERATION_ATTACHMENT_KINDS, IMAGE_GENERATION_ENDPOINTS, IMAGE_GENERATION_KINDS,
    IMAGE_GENERATION_MAX_REPLY_BYTES,
    IMAGE_GENERATION_TIMEOUT_SECONDS,
)
from ..redaction import _scrub_log_text
from .accounts import ProviderConfig
from .base import _MODEL_LIST_MAX_PAGES, _error_body, _is_expired, _parse_provider_error, _read_json

# OpenAI chat models documented to run the Responses API image tool
# (https://developers.openai.com/api/docs/guides/tools-image-generation, "Supported models"):
# chat-latest and the GPT-5.2-and-later and GPT-6 families with their named variants.
_OPENAI_IMAGE_TOOL_MODEL_RE = re.compile(
    r"^(?:chat-latest|gpt-5\.(?:[2-9]|\d{2,})|gpt-6(?:\.\d+)?)(?:-(?:pro|mini|cyber|luna|sol|terra|astra))?$")

# MiniMax's two image models (the second is faster and not on every plan), and Qwen's four, all of
# which answer in base64. Qwen's 3.0 models take one to three source pictures, its 2.1 models up to ten.
_MINIMAX_IMAGE_MODELS = ("MiniMax-H3-Image", "MiniMax-H3-Image-Highspeed")
_QWEN_IMAGE_MODELS = ("qwen-image-2.1-pro", "qwen-image-2.1-turbo", "qwen-image-3.0", "qwen-image-3.0-pro")
_QWEN_IMAGE_MODEL_RE = re.compile(r"^qwen-image-(?:3\.0(?:-pro)?|2\.1-(?:pro|turbo))$")
_QWEN_3_IMAGE_MODEL_RE = re.compile(r"^qwen-image-3\.0(?:-|$)")
_QWEN_3_MAX_SOURCE_PICTURES = 3

# OpenAI processes and stores its GPT Image 2.6 models in the United States only, so a Europe
# account does not offer them (https://developers.openai.com/api/docs/guides/data-residency).
_OPENAI_US_ONLY_IMAGE_PREFIX = "gpt-image-2.6"
# Google shut its preview image models down, and OpenRouter keeps them on its image list with no
# date; only the expiration_date on their rows in its general model list says so.
_OPENROUTER_GEMINI_PREVIEW_RE = re.compile(r"^google/gemini-.+-preview$")

_TIMEOUT = ClientTimeout(total=IMAGE_GENERATION_TIMEOUT_SECONDS, connect=10, sock_connect=10)
_LIST_TIMEOUT = ClientTimeout(total=30, connect=10, sock_connect=10)


class ImageGenerationError(Exception):
    """The provider made no usable picture; the message is safe to show."""


@dataclass(frozen=True)
class GeneratedImage:
    """One picture a provider returned, typed and sized from its own bytes."""

    data: bytes
    mime_type: str
    width: int | None
    height: int | None
    revised_prompt: str | None = None


def image_generation_supported(kind: str, endpoint_id: str | None = None) -> bool:
    """Whether Phoenix can make pictures through this kind, on this endpoint choice when one is given."""
    rule = IMAGE_GENERATION_ENDPOINTS.get(kind)
    return kind in IMAGE_GENERATION_KINDS and (rule is None or (endpoint_id or rule[1]) in rule[0])


def image_attachments_supported(kind: str) -> bool:
    return kind in IMAGE_GENERATION_ATTACHMENT_KINDS


def _headers(cfg: ProviderConfig) -> dict[str, str]:
    if cfg.kind == "gemini":
        return {"content-type": "application/json", "x-goog-api-key": cfg.api_key or ""}
    return {"content-type": "application/json", "Authorization": f"Bearer {cfg.api_key or ''}"}


# OpenCode Console serves each vendor's image models on that vendor's route under one Bearer key:
# id prefix, the wire Phoenix speaks there, and the route's path in place of /openai/v1.
_OPENCODE_IMAGE_ROUTES = (
    ("gpt-image", "opencode", "/openai/v1"),
    ("muse-image", "opencode", "/openai/v1"),
    ("grok-imagine", "grok", "/xai/v1"),
    ("gemini-nano-banana", "gemini", "/google/v1beta"),
    ("seedream", "openrouter", "/openrouter/api/v1"),
)


def _gemini_root(cfg: ProviderConfig) -> str:
    """Gemini's native API root; the account stores its OpenAI-compatible address."""
    base = cfg.base_url.rstrip("/")
    return base[: -len("/openai")] if base.endswith("/openai") else base


def openai_image_tool_model(model: str) -> bool:
    """Whether an OpenAI model draws through the Responses image tool rather than the Images API."""
    return "image" not in model.lower() and bool(_OPENAI_IMAGE_TOOL_MODEL_RE.match(model))


def _data_uri(image: dict[str, str]) -> str:
    return f"data:{image['mime_type']};base64,{image['data']}"


def _picture(raw: Any, revised_prompt: Any = None) -> GeneratedImage:
    """Decode one base64 picture and read its type and size from its header."""
    if not isinstance(raw, str) or not raw:
        raise ImageGenerationError("The provider returned no picture.")
    try:
        data = base64.b64decode(raw, validate=True)
    except (ValueError, binascii.Error):
        raise ImageGenerationError("The provider returned a picture that could not be read.") from None
    header = image_kind_and_size(data)
    if header is not None:
        mime_type, width, height = header
    elif len(data) >= 30 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mime_type, width, height = "image/webp", None, None
    else:
        raise ImageGenerationError("The provider returned a picture in a format Phoenix can't read.")
    prompt = revised_prompt if isinstance(revised_prompt, str) and revised_prompt.strip() else None
    return GeneratedImage(data, mime_type, width or None, height or None, prompt)


_KEY_MIN_CHARS = 8


def _said(cfg: ProviderConfig, text: str) -> str:
    """A provider's own words without the account's key, which no general rule knows by its shape."""
    if cfg.api_key and len(cfg.api_key) >= _KEY_MIN_CHARS:  # a server without sign-in may hold a stand-in as short as a letter
        text = text.replace(cfg.api_key, "<redacted>")
    return _scrub_log_text(text)[:AGENT_CHAT_PROVIDER_DETAIL_CHARS]


async def _post(session: ClientSession, url: str, cfg: ProviderConfig, body: dict) -> Any:
    """POST once and return the parsed reply; any failure raises ImageGenerationError."""
    try:
        async with session.post(url, headers=_headers(cfg), data=json.dumps(body), timeout=_TIMEOUT,
                                allow_redirects=False) as resp:
            if resp.status != 200:
                detail = _parse_provider_error(await _error_body(resp))[0]
                detail = _said(cfg, detail)
                raise ImageGenerationError(
                    f"The provider refused the picture (HTTP {resp.status})" + (f": {detail}" if detail else "."))
            return await _read_reply(resp)
    except asyncio.TimeoutError:
        raise ImageGenerationError(
            f"The provider sent no picture within {IMAGE_GENERATION_TIMEOUT_SECONDS // 60} minutes.") from None
    except ClientError:
        raise ImageGenerationError("Could not reach the provider.") from None


async def _read_reply(resp: Any) -> Any:
    raw = bytearray()
    async for chunk in resp.content.iter_chunked(65536):
        raw.extend(chunk)
        if len(raw) > IMAGE_GENERATION_MAX_REPLY_BYTES:
            raise ImageGenerationError("The provider's reply is larger than Phoenix accepts.")
    try:
        return json.loads(raw) if raw.strip() else None
    except (ValueError, RecursionError):
        raise ImageGenerationError("The provider's reply could not be read.") from None


def _first(rows: Any) -> dict:
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows[0]
    raise ImageGenerationError("The provider returned no picture.")


def _check_source_count(images: list[dict[str, str]], limit: int | None) -> None:
    """Refuse more source pictures than the model takes; None is no known limit."""
    if limit is None or len(images) <= limit:
        return
    if limit == 0:
        raise ImageGenerationError("This model can't take source pictures.")
    raise ImageGenerationError(f"This model takes at most {limit} source picture{'s' if limit != 1 else ''}.")


def _reference_range(row: dict) -> tuple[int, int | None]:
    """The fewest and most source pictures an OpenRouter image row takes; None is no stated maximum.

    A row states the range in ``supported_parameters.input_references``; a row without it that
    lists no image input takes none.
    """
    params = row.get("supported_parameters")
    refs = params.get("input_references") if isinstance(params, dict) else None
    if refs is None:
        architecture = row.get("architecture")
        inputs = architecture.get("input_modalities") if isinstance(architecture, dict) else None
        return 0, (0 if isinstance(params, dict) and isinstance(inputs, list) and "image" not in inputs else None)
    if not isinstance(refs, dict):
        return 0, None
    low, high = refs.get("min"), refs.get("max")
    low = low if isinstance(low, int) and not isinstance(low, bool) and low > 0 else 0
    high = high if isinstance(high, int) and not isinstance(high, bool) and high >= 0 else None
    return low, high


async def _openrouter_source_limit(session: ClientSession, base: str, cfg: ProviderConfig) -> int | None:
    """The most source pictures OpenRouter lists for the account's model; None when its list can't say."""
    try:
        reply = await _get(session, f"{base}/images/models", cfg)
    except (ClientError, asyncio.TimeoutError, ValueError):
        return None
    for row in (reply.get("data") if isinstance(reply, dict) else None) or []:
        if isinstance(row, dict) and row.get("id") == cfg.model:
            return _reference_range(row)[1]
    return None


async def _openrouter_retired_previews(session: ClientSession, base: str, cfg: ProviderConfig,
                                       models: list[str]) -> set[str]:
    """Gemini preview image ids whose row in OpenRouter's model list names an expiration, passed or not.

    Empty when the list holds none or can't be read: a model is dropped only on that evidence.
    """
    previews = {model for model in models if _OPENROUTER_GEMINI_PREVIEW_RE.match(model)}
    if not previews:
        return set()
    try:
        reply = await _get(session, f"{base}/models", cfg)
    except (ClientError, asyncio.TimeoutError, ValueError):
        return set()
    return {row["id"] for row in (reply.get("data") if isinstance(reply, dict) else None) or []
            if isinstance(row, dict) and row.get("id") in previews and row.get("expiration_date")}


async def async_generate_image(
    session: ClientSession, cfg: ProviderConfig, prompt: str, images: list[dict[str, str]],
) -> GeneratedImage:
    """Make one picture from ``prompt`` and any source ``images`` (base64 data and MIME type).

    Raises ImageGenerationError when the account kind has no image API Phoenix uses, when it or
    the model takes no source pictures or fewer than are given, or when the provider makes no
    usable picture.
    """
    if not image_generation_supported(cfg.kind, cfg.endpoint_id):
        raise ImageGenerationError("This provider account can't make pictures in Phoenix.")
    if images and not image_attachments_supported(cfg.kind):
        raise ImageGenerationError("This provider account can't take source pictures.")
    if cfg.kind == "qwen" and _QWEN_3_IMAGE_MODEL_RE.match(cfg.model):
        _check_source_count(images, _QWEN_3_MAX_SOURCE_PICTURES)
    base = cfg.base_url.rstrip("/")
    wire = cfg.kind
    if cfg.kind == "opencode":
        route = next((route for route in _OPENCODE_IMAGE_ROUTES if cfg.model.startswith(route[0])), None)
        if route is None:
            raise ImageGenerationError("Phoenix can't make pictures with this OpenCode model.")
        wire, base = route[1], base.removesuffix("/openai/v1") + route[2]
    if wire == "gemini":
        parts: list[dict] = [{"text": prompt}]
        parts += [{"inline_data": {"mime_type": image["mime_type"], "data": image["data"]}} for image in images]
        root = _gemini_root(cfg) if cfg.kind == "gemini" else base
        reply = await _post(session, f"{root}/models/{cfg.model}:generateContent", cfg, {
            "contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
        })
        candidates = reply.get("candidates") if isinstance(reply, dict) else None
        candidate = candidates[0] if isinstance(candidates, list) and candidates and isinstance(candidates[0], dict) else None
        content = candidate.get("content") if candidate else None
        for part in (content.get("parts") if isinstance(content, dict) else None) or []:
            if not isinstance(part, dict) or part.get("thought") is True:
                # A thinking model's draft pictures are marked as thoughts; the answer comes after them.
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                return _picture(inline["data"])
        raise _gemini_no_picture(cfg, reply, candidate)
    if wire == "openrouter":
        if images and cfg.kind == "openrouter":
            _check_source_count(images, await _openrouter_source_limit(session, base, cfg))
        body: dict[str, Any] = {"model": cfg.model, "prompt": prompt, "n": 1, "response_format": "b64_json"}
        if images:
            body["input_references"] = [{"type": "image_url", "image_url": {"url": _data_uri(image)}}
                                        for image in images]
        reply = await _post(session, f"{base}/images", cfg, body)
        row = _first(reply.get("data") if isinstance(reply, dict) else None)
        return _picture(row.get("b64_json"), row.get("revised_prompt"))
    if cfg.kind == "chatgpt" and openai_image_tool_model(cfg.model):
        return await _openai_image_tool(session, cfg, prompt, images)
    body = {"model": cfg.model, "prompt": prompt, "n": 1}
    if cfg.kind == "minimax":
        # The account stores the Anthropic-format address; the images API lives under /v1 on the same host.
        base = base.removesuffix("/anthropic") + "/v1"
    if wire in ("grok", "minimax", "qwen"):
        body["response_format"] = "b64_json"
    if wire == "grok":
        # xAI takes one source picture as "image" and several as "images", never both.
        if len(images) == 1:
            body["image"] = {"url": _data_uri(images[0])}
        elif images:
            body["images"] = [{"url": _data_uri(image)} for image in images]
    elif wire == "qwen":
        # Qwen edits on the generation path, with the pictures in "image".
        if images:
            body["image"] = [_data_uri(image) for image in images]
    elif images:
        # GPT image models always answer in base64 and refuse response_format.
        body["images"] = [{"image_url": _data_uri(image)} for image in images]
    if wire == "minimax":
        # base64 replies have an area limit that the default (4K) can exceed.
        body["area"] = "1K"
    # Qwen edits on the generation path. MiniMax's generation path ignores source pictures, so it edits.
    path = "images/edits" if images and wire != "qwen" else "images/generations"
    reply = await _post(session, f"{base}/{path}", cfg, body)
    row = _first(reply.get("data") if isinstance(reply, dict) else None)
    refusal = row.get("error")
    if refusal:
        said = refusal.get("message") if isinstance(refusal, dict) else refusal
        said = _said(cfg, str(said or "").strip())
        raise ImageGenerationError("The provider refused the picture" + (f": {said}" if said else "."))
    return _picture(row.get("b64_json"), row.get("revised_prompt"))


def _gemini_no_picture(cfg: ProviderConfig, reply: Any, candidate: dict | None) -> ImageGenerationError:
    """Why Gemini made no picture: its block reason, finish reason and the model's own words."""
    feedback = reply.get("promptFeedback") if isinstance(reply, dict) else None
    reasons = []
    block = feedback.get("blockReason") if isinstance(feedback, dict) else None
    if isinstance(block, str) and block:
        reasons.append(f"the prompt was blocked ({block})")
    finish = candidate.get("finishReason") if candidate else None
    if isinstance(finish, str) and finish not in ("", "STOP"):
        reasons.append(f"finish reason {finish}")
    content = candidate.get("content") if candidate else None
    said = " ".join(part["text"].strip() for part in (content.get("parts") if isinstance(content, dict) else None) or []
                    if isinstance(part, dict) and isinstance(part.get("text"), str) and part["text"].strip())
    if said:
        reasons.append(f"the model said \"{said}\"")
    detail = _said(cfg, "; ".join(reasons))
    return ImageGenerationError("The provider returned no picture" + (f": {detail}" if detail else "."))


def _openai_failure(cfg: ProviderConfig, items: list[dict], reply: Any) -> str:
    """OpenAI's own reason for a missing picture: the tool call's error, the response's, or why it stopped."""
    reasons = []
    for item in items:
        error = item.get("error") if item.get("type") == "image_generation_call" else None
        if isinstance(error, dict):
            reasons.append(" ".join(str(error[key]) for key in ("code", "message") if error.get(key)))
    error = reply.get("error") if isinstance(reply, dict) else None
    if isinstance(error, dict) and error.get("message"):
        reasons.append(str(error["message"]))
    stopped = reply.get("incomplete_details") if isinstance(reply, dict) else None
    if isinstance(stopped, dict) and stopped.get("reason"):
        reasons.append(f"stopped: {stopped['reason']}")
    return _said(cfg, "; ".join(reason for reason in reasons if reason).strip())


async def _openai_image_tool(
    session: ClientSession, cfg: ProviderConfig, prompt: str, images: list[dict[str, str]],
) -> GeneratedImage:
    """One Responses request with the hosted image tool forced: the chat model plans, a GPT Image model draws."""
    content: list[dict] = [{"type": "input_image", "image_url": _data_uri(image), "detail": "auto"} for image in images]
    content.append({"type": "input_text", "text": prompt})
    reply = await _post(session, f"{cfg.base_url.rstrip('/')}/responses", cfg, {
        "model": cfg.model, "store": False, "input": [{"role": "user", "content": content}],
        "tools": [{"type": "image_generation"}], "tool_choice": {"type": "image_generation"},
    })
    output = reply.get("output") if isinstance(reply, dict) else None
    items = [item for item in output if isinstance(item, dict)] if isinstance(output, list) else []
    for item in items:
        if item.get("type") == "image_generation_call" and item.get("result"):
            return _picture(item["result"], item.get("revised_prompt"))
    said = "".join(part.get("text", "") for item in items if item.get("type") == "message"
                   for part in (item.get("content") or []) if isinstance(part, dict) and isinstance(part.get("text"), str))
    said = _said(cfg, said.strip()) or _openai_failure(cfg, items, reply)
    raise ImageGenerationError("The model made no picture" + (f": {said}" if said else "."))


async def async_list_image_models(session: ClientSession, cfg: ProviderConfig) -> list[str]:
    """The models this account offers for image generation; empty when it lists none.

    OpenAI lists every model, so only its GPT Image models and the chat models documented to run
    the image tool stay, those with an announced shutdown last. Gemini's list carries no output
    type, so its image models are the generateContent models named ``image``. A row past its
    shutdown or expiration date is left out.
    """
    if not image_generation_supported(cfg.kind, cfg.endpoint_id):
        return []
    base = cfg.base_url.rstrip("/")
    retiring: set[str] = set()
    try:
        if cfg.kind == "gemini":
            models: list[str] = []
            token = ""
            for _ in range(_MODEL_LIST_MAX_PAGES):
                url = f"{_gemini_root(cfg)}/models?pageSize=1000" + (f"&pageToken={token}" if token else "")
                reply = await _get(session, url, cfg)
                for row in (reply.get("models") if isinstance(reply, dict) else None) or []:
                    name = row.get("name") if isinstance(row, dict) else None
                    methods = row.get("supportedGenerationMethods") if isinstance(row, dict) else None
                    # Google's newest image models carry the family name, not "image", in the id.
                    if (isinstance(name, str) and re.search(r"image|nano-banana", name, re.I)
                            and isinstance(methods, list) and "generateContent" in methods):
                        models.append(name.removeprefix("models/"))
                following = reply.get("nextPageToken") if isinstance(reply, dict) else None
                if not isinstance(following, str) or not following:
                    break
                token = following
        elif cfg.kind == "minimax":
            # MiniMax documents no model list for images; these are its documented models.
            models = list(_MINIMAX_IMAGE_MODELS)
        else:
            path, key = {"grok": ("image-generation-models", "models"),
                         "openrouter": ("images/models", "data")}.get(cfg.kind, ("models", "data"))
            # Console's model catalogue sits beside the per-vendor routes, not under the OpenAI one.
            root = base.removesuffix("/openai/v1") + "/v1" if cfg.kind == "opencode" else base
            reply = await _get(session, f"{root}/{path}", cfg)
            rows = [row for row in (reply.get(key) if isinstance(reply, dict) else None) or []
                    if isinstance(row, dict) and isinstance(row.get("id"), str) and not _is_expired(row)]
            models = [row["id"] for row in rows]
            if cfg.kind == "chatgpt":
                models = [model for model in models
                          if "image" in model.lower() or openai_image_tool_model(model)]
                if cfg.endpoint_id == "eu":
                    models = [model for model in models if not model.lower().startswith(_OPENAI_US_ONLY_IMAGE_PREFIX)]
                retiring = {row["id"] for row in rows if row.get("shutdown_date")}
            elif cfg.kind == "openrouter":
                # A model that needs a source picture can't draw from words alone.
                models = [row["id"] for row in rows if _reference_range(row)[0] == 0]
                retired = await _openrouter_retired_previews(session, base, cfg, models)
                models = [model for model in models if model not in retired]
            elif cfg.kind == "meta":
                # Meta's contributor models are not the production ones.
                models = [model for model in models if "image" in model.lower() and "contributor" not in model.lower()]
            elif cfg.kind == "opencode":
                # Console lists every model; its image rows carry the type, on the routes Phoenix speaks.
                models = [row["id"] for row in rows if row.get("type") == "image"
                          and row["id"].startswith(tuple(route[0] for route in _OPENCODE_IMAGE_ROUTES))]
            elif cfg.kind == "qwen":
                models = [model for model in models if _QWEN_IMAGE_MODEL_RE.match(model)] or list(_QWEN_IMAGE_MODELS)
    except (ClientError, asyncio.TimeoutError, ValueError):
        return []
    usable = (m for m in models if len(m) <= AGENT_CHAT_MAX_MODEL_ID_LENGTH and m.isprintable())
    return sorted(dict.fromkeys(usable), key=lambda model: (model in retiring, model))[:AGENT_CHAT_MAX_CATALOG_MODELS]


async def _get(session: ClientSession, url: str, cfg: ProviderConfig) -> Any:
    async with session.get(url, headers=_headers(cfg), timeout=_LIST_TIMEOUT, allow_redirects=False) as resp:
        if resp.status != 200:
            raise ValueError(f"HTTP {resp.status}")
        return await _read_json(resp)
