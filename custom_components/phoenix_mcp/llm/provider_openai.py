"""The OpenAI-compatible Chat Completions provider client."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from urllib.parse import quote
from typing import Any, AsyncIterator, Iterator

from aiohttp import ClientError, ClientSession, SocketTimeoutError

from ..conversation_log import record_rejected_tool
from ..catalog_text import LocalizedReason
from .accounts import PROVIDER_DEFINITIONS, ProviderConfig
from .base import (
    _ArgumentText, _bounded_catalog, _CHAT_TIMEOUT, _LOCAL_CHAT_TIMEOUT, SilentStreamError, _created_map, _epoch, _error_body, _FINISH_FAILURES,
    _GEMINI_BAD_KEY, _MODEL_LIST_MAX_PAGES, _gemini_tool_slot, _http_failure, _http_failure_code, _IMAGE_PROBE_TIMEOUT,
    _invalid_tool_calls, _invalid_tools_error, _is_expired, _json_error_hint,
    _MISTRAL_RATE_LIMIT_HEADER_FIELDS, _model_result_text, _norm,
    _infron_capabilities, _norm_stop, _ollama_capabilities, _openrouter_capabilities, _parse_provider_error,
    _ParseBudget, _PROBE_TIMEOUT, _provider_object, _provider_tool, _ProviderResponseError, _raise_stream_error,
    _rate_limit_headers, _read_json, _REFUSAL_STATUSES, _refused_option,
    drop_reply_format, reply_format_body, reply_format_refused,
    _REPLAY_REASONING_FIELDS, _REPLAY_REASONING_KINDS, _RETRY_AFTER_HEADER_FIELDS, _azure_minute_limit, _mistral_window_wait, _retry_transient, _RETRYABLE_STATUSES,
    _silent_stream_error, _sse_lines, _ThinkSplitter, _tool_call_problem,
    _total_provider_response, _usage_int, _valid_tool_call, EV_DONE, EV_ERROR, EV_INVALID_TOOLS,
    EV_TEXT, EV_THINKING, EV_TOOL, EV_USAGE,
)
from ..model_selection import ollama_cloud_model
from ..provider_constants import (
    AGENT_CHAT_DEEPSEEK_MAX_TOKENS, AGENT_CHAT_NVIDIA_MAX_TOKENS, AGENT_CHAT_OPENCODE_CHAT_MODELS,
    AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL, AGENT_CHAT_OPENCODE_LEGACY_CHAT_EXCEPTIONS,
    AGENT_CHAT_OLLAMA_REPLY_SHARE, AGENT_CHAT_PROBE_IMAGE_MAX_TOKENS, AGENT_CHAT_PROMPT_CHARS_PER_TOKEN,
    AGENT_CHAT_REASONING_PROBE_MAX_TOKENS, AGENT_CHAT_CLOUDFLARE_MODELS_QUERY, AGENT_CHAT_LOCAL_NATIVE_MODELS_PATH,
    AGENT_CHAT_LOCAL_NATIVE_SERVER, AGENT_CHAT_LOCAL_REASONING_WIRE, AGENT_CHAT_LOCAL_SERVER_OWNERS,
    AGENT_CHAT_LOCAL_PROPS_PATH, AGENT_CHAT_LOCAL_THINKING_OFF_METHODS,
    AGENT_CHAT_EFFORT_LEVEL_ORDER, AGENT_CHAT_BEDROCK_PROFILES_PATH, AGENT_CHAT_AZURE_API_PATH, AGENT_CHAT_AZURE_DEPLOYMENTS_PATH,
    AGENT_CHAT_LOCAL_FIRST_DATA_SECONDS, AGENT_CHAT_LOCAL_SERVER_KINDS, GEMINI_ROUTED_MODELS, KIMI_RETIRING_MODELS,
)


# OpenAI's /models lists everything the key can access, which includes many
# non-chat models (embeddings, audio/realtime/transcribe/tts, image, moderation,
# completions-only "-instruct", and web-search variants that reject tool use).
# They are all "public" to the key, but only chat-capable models belong in the
# agentCLI model dropdown, so only the chat families are kept.
_CHATGPT_INCLUDE_RE = re.compile(r"^(gpt-|o\d|chatgpt-)", re.I)
_CHATGPT_EXCLUDE_RE = re.compile(
    r"audio|realtime|transcribe|tts|image|embedding|whisper|moderation|"
    r"dall-e|search|instruct|codex|deep-research|computer-use|cyber|daybreak|"
    r"(?:^|[-_/.:])(?:live|pro)(?:$|[-_/.:])",
    re.I,
)


def _filter_chatgpt_models(models: list[str]) -> list[str]:
    chat = [m for m in models
            if _CHATGPT_INCLUDE_RE.match(m) and not _CHATGPT_EXCLUDE_RE.search(m)]
    return chat or models


# Identifier fragments that prove a catalogue entry is not a chat model: media
# generation (image, video, voice, music), speech, embeddings and rerankers,
# moderation and safety classifiers, and live-session or translation products.
_NON_CHAT_MODEL_RE = re.compile(
    r"embed|rerank|re-rank|image|imagen|imagine|audio|realtime|transcrib|tts|"
    r"whisper|moderation|dall-e|speech|voice|video|veo-|lyria|kinfra|"
    r"guard|safeguard|orpheus|computer-use|(?:^|/)hy-(?:mt|3d)|"
    r"(?:^|[-_/.:])(?:live|stt|asr|translate)(?:$|[-_/.:])",
    re.I,
)


def _filter_generic_chat_models(models: list[str]) -> list[str]:
    """Drop catalog entries whose identifiers prove they are not chat models."""
    chat = sorted(model for model in models if not _NON_CHAT_MODEL_RE.search(model))
    return chat or sorted(models)


def _bionic_capabilities(rows: list[dict]) -> dict[str, dict]:
    """What Bionic declares for each language model: vision, tool training and reasoning options.

    Its reasoning options become effort levels on the reasoning_effort wire; a model offering only off
    and on gets an on/off switch. A model not trained for tools can still try them, so only a trained
    one is marked. A model that declares capabilities but no reasoning does not reason.
    """
    out: dict[str, dict] = {}
    for row in rows:
        caps = row.get("capabilities")
        if row.get("type") != "llm" or not isinstance(caps, dict):
            continue
        entry: dict[str, Any] = {}
        if isinstance(caps.get("vision"), bool):
            entry["vision"] = caps["vision"]
        if caps.get("trained_for_tool_use") is True:
            entry["tools"] = True
        reasoning: dict = caps["reasoning"] if isinstance(caps.get("reasoning"), dict) else {}
        options = reasoning.get("allowed_options")
        if isinstance(options, list):
            wire = {AGENT_CHAT_LOCAL_REASONING_WIRE.get(option, option) for option in options if isinstance(option, str)}
            levels = [level for level in AGENT_CHAT_EFFORT_LEVEL_ORDER if level in wire]
            entry["thinking"] = True
            if any(level != "none" for level in levels):
                entry["effort_levels"] = levels
                default = reasoning.get("default")
                default = AGENT_CHAT_LOCAL_REASONING_WIRE.get(default, default) if isinstance(default, str) else None
                if default in levels:
                    entry["thinking_default"] = default
            else:
                entry["effort"] = False
        elif "reasoning" not in caps:
            entry["thinking"] = False
        out[row["key"]] = entry
    return out


def _llamacpp_capabilities(props: dict | None) -> dict:
    """What llama.cpp reports about its loaded model: image support, tool support, effort levels.

    Its effort levels are those its chat template reads, sent as reasoning_effort. A template without
    native tool calls still gets llama.cpp's generic format, so only native support is marked.
    """
    entry: dict[str, Any] = {}
    modalities = props.get("modalities") if isinstance(props, dict) else None
    if isinstance(modalities, dict) and isinstance(modalities.get("vision"), bool):
        entry["vision"] = modalities["vision"]
    caps = props.get("chat_template_caps") if isinstance(props, dict) else None
    if isinstance(caps, dict):
        if caps.get("supports_tool_calls") is True:
            entry["tools"] = True
        levels = caps.get("reasoning_effort_levels")
        if caps.get("supports_reasoning_effort") is True and isinstance(levels, list):
            ordered = [level for level in AGENT_CHAT_EFFORT_LEVEL_ORDER if level in levels]
            if ordered:
                entry["thinking"] = True
                entry["effort_levels"] = ordered
    return entry


def local_thinking_off(method: str) -> dict:
    """The request fields that turn a local server's thinking off by one of its off methods."""
    if method == "enable_thinking":
        return {"chat_template_kwargs": {"enable_thinking": False}}
    return {"reasoning_effort": "none"}


def _filter_local_models(models: list[str]) -> list[str]:
    """A local server's chat models, judged by file name: llama.cpp lists a model by its path."""
    chat = sorted(model for model in models if not _NON_CHAT_MODEL_RE.search(re.split(r"[/\\]", model)[-1]))
    return chat or sorted(models)


def _filter_together_models(data: list[dict]) -> list[str]:
    """Together publishes a bare array with an explicit model type."""
    chat = sorted(
        str(model["id"]) for model in data
        if model.get("id") and model.get("type") == "chat"
    )
    return chat or sorted(str(model["id"]) for model in data if model.get("id"))


def _azure_deployments(deployments: Any, catalog: Any) -> tuple[list[str], dict[str, float]]:
    """The chat deployments of an Azure resource, and each one's model release time.

    A deployment is kept once it has succeeded, unless Azure's catalog says its model cannot chat or
    has passed its retirement date; a model the catalog does not list is judged by its name. A
    request names the deployment, while the release time is the model's, so the newest model leads.
    """
    rows = {row["id"]: row for row in (catalog if isinstance(catalog, list) else [])
            if isinstance(row, dict) and isinstance(row.get("id"), str)}
    now = time.time()
    names: list[str] = []
    created: dict[str, float] = {}
    for row in deployments if isinstance(deployments, list) else []:
        if not isinstance(row, dict) or row.get("status") != "succeeded":
            continue
        name, model = row.get("id"), row.get("model")
        if not isinstance(name, str) or not name or not isinstance(model, str):
            continue
        listed = rows.get(model)
        if listed is None:
            if _NON_CHAT_MODEL_RE.search(model) or _NON_CHAT_MODEL_RE.search(name):
                continue
        else:
            capabilities = listed.get("capabilities")
            retired = _epoch((listed.get("deprecation") or {}).get("inference")
                             if isinstance(listed.get("deprecation"), dict) else None)
            if (isinstance(capabilities, dict) and capabilities.get("chat_completion") is False) or (
                    retired is not None and retired <= now):
                continue
        names.append(name)
        stamp = _epoch((listed or {}).get("created_at")) or _epoch(row.get("created_at"))
        if stamp:
            created[name] = stamp
    return sorted(names), created


def _bedrock_models(models: Any, profiles: Any) -> tuple[list[str], dict[str, float]]:
    """The models a Bedrock account can chat with, and each one's release time.

    Only a model that lists the OpenAI chat API, answers in text and is not retired is kept. One that
    allows on-demand calls is named by its own id; one that is cross-Region only is named by its
    profile, a Region-group one before a global one, and is left out when the Region offers none.
    """
    by_model: dict[str, list[str]] = {}
    for row in profiles if isinstance(profiles, list) else []:
        if not isinstance(row, dict) or row.get("status") != "ACTIVE" or not isinstance(row.get("inferenceProfileId"), str):
            continue
        if row.get("type", "SYSTEM_DEFINED") != "SYSTEM_DEFINED":
            # An application profile is the account's own alias, which the chat API does not accept.
            continue
        for member in row.get("models") or []:
            arn = member.get("modelArn") if isinstance(member, dict) else None
            if isinstance(arn, str) and "foundation-model/" in arn:
                by_model.setdefault(arn.rsplit("foundation-model/", 1)[1], []).append(row["inferenceProfileId"])
    names: list[str] = []
    created: dict[str, float] = {}
    for row in models if isinstance(models, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("modelId"), str):
            continue
        apis = row.get("inferenceAPIsSupported")
        lifecycle = row.get("modelLifecycle")
        if not (isinstance(apis, dict) and apis.get("openAiChatCompletions") is True
                and row.get("outputModalities") == ["TEXT"]
                and isinstance(lifecycle, dict) and lifecycle.get("status") == "ACTIVE"):
            continue
        modes = row.get("inferenceTypesSupported")
        if isinstance(modes, list) and "ON_DEMAND" in modes:
            name = row["modelId"]
        else:
            ids = sorted(by_model.get(row["modelId"], []), key=lambda value: (value.startswith("global."), value))
            if not ids:
                continue
            name = ids[0]
        names.append(name)
        stamp = _epoch(lifecycle.get("startOfLifeTime"))
        if stamp:
            created[name] = stamp
    return sorted(names), created


def _filter_cloudflare_models(data: list) -> list[str]:
    """Workers AI text-generation models that can call tools.

    The search lists every task's models under their @cf/ names. When the catalog marks
    function calling, only those models qualify, since an agent turn needs tools.
    """
    rows = [row for row in data if isinstance(row, dict) and isinstance(row.get("name"), str)
            and row["name"].startswith("@")
            and (not isinstance(row.get("task"), dict) or row["task"].get("name") == "Text Generation")]

    def tools(row: dict) -> bool | None:
        for prop in row.get("properties") or []:
            if isinstance(prop, dict) and prop.get("property_id") == "function_calling":
                return str(prop.get("value")).lower() == "true"
        return None

    declared = any(tools(row) is not None for row in rows)
    return sorted({row["name"] for row in rows if not declared or tools(row)})


def _strip_models_prefix(model_id: str) -> str:
    # Google's /models lists ids as "models/gemini-...", but the chat endpoint's
    # model field wants the bare name.
    return model_id[len("models/"):] if model_id.startswith("models/") else model_id


def _filter_gemini_models(models: list[str]) -> list[str]:
    """Keep Gemini chat models (drop embedding/imagen/aqa), bare-named."""
    out = []
    for m in models:
        mid = _strip_models_prefix(m)
        low = mid.lower()
        if low.startswith("gemini") and not _NON_CHAT_MODEL_RE.search(low) \
                and not re.search(r"native-audio|robotics|omni|aqa|translate|decision|nano-banana", low):
            out.append(mid)
    return out or [_strip_models_prefix(m) for m in models]


def _filter_openrouter_models(data: list[dict]) -> list[str]:
    """Keep OpenRouter models that advertise "tools" in supported_parameters.

    A model without it cannot drive Phoenix MCP's tools. Sorted for a stable
    dropdown; falls back to every id if none advertise it (schema drift).
    """
    def _text_only(row: dict) -> bool:
        outputs = (row.get("architecture") or {}).get("output_modalities")
        return not isinstance(outputs, list) or outputs == ["text"]

    live = [m for m in data if m.get("id") and not str(m["id"]).endswith(":batch")
            and _text_only(m)]
    tool_ids = sorted(m["id"] for m in live if "tools" in (m.get("supported_parameters") or []))
    return tool_ids or sorted(m["id"] for m in data if m.get("id"))


def _renamed_reasoning(message: Any, field: str) -> Any:
    """An assistant message with its replayed reasoning under ``field``; any other message unchanged."""
    if not isinstance(message, dict) or message.get("role") != "assistant" or "reasoning_content" not in message:
        return message
    renamed = {key: value for key, value in message.items() if key != "reasoning_content"}
    renamed[field] = message["reasoning_content"]
    return renamed


def _reasoned(reply: Any) -> bool:
    """Whether a finished Chat Completion shows reasoning, as text or as counted tokens."""
    choices = reply.get("choices") if isinstance(reply, dict) else None
    message = choices[0].get("message") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
    if isinstance(message, dict) and any(message.get(field) for field in ("reasoning", "reasoning_content", "reasoning_details")):
        return True
    usage = reply.get("usage") if isinstance(reply, dict) else None
    details = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    tokens = details.get("reasoning_tokens") if isinstance(details, dict) else None
    return isinstance(tokens, int) and tokens > 0


def _filter_infron_models(data: list[dict]) -> list[str]:
    """Keep Infron's tool-capable text models reachable through Chat Completions.

    The catalog also lists media, embedding and Responses-only models. Sorted for a stable
    dropdown; falls back to every id if none qualify (schema drift).
    """
    rows = [m for m in data if isinstance(m, dict) and m.get("id")]
    return sorted(
        str(m["id"]) for m in rows
        if m.get("category_type") == "LLM" and m.get("supports_function_calling") is True
        and m.get("output_modalities") == ["text"]
        and "openai" in (m.get("supported_endpoint_types") or [])
        and not m.get("deprecated") and not m.get("is_display_only")
    ) or sorted(str(m["id"]) for m in rows)


def _ollama_remote_models(rows: Any) -> set[str]:
    """Names on a local Ollama server's /api/tags that run on ollama.com: a cloud tag or a remote host."""
    out: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        name = row.get("name") or row.get("model") if isinstance(row, dict) else None
        if isinstance(name, str) and (ollama_cloud_model(name) or row.get("remote_host") or row.get("remote_model")):
            out.add(name)
    return out


def _filter_mistral_models(data: list[dict]) -> list[str]:
    """Keep active Mistral models declared fit for tool-driven chat.

    A model must declare completion_chat and function_calling. If that schema disappears entirely,
    fall back to active ids rather than an empty account.
    """
    # A deprecated model stays selectable until Mistral stops listing it (its
    # capabilities mark it, which keeps it out of automatic mode). The superseded
    # native reasoning line and Labs models are not offered for tool work.
    active = [
        m for m in data
        if m.get("id") and m.get("archived") is not True
        and not re.search(r"^labs-|magistral", str(m["id"]), re.I)
    ]
    if not any(isinstance(m.get("capabilities"), dict) for m in active):
        return [m["id"] for m in active]
    return [
        m["id"] for m in active
        if m.get("capabilities", {}).get("completion_chat") is True
        and m.get("capabilities", {}).get("function_calling") is True
    ]


def _gemini_routed_capabilities(models: list[str], today: str) -> dict[str, dict]:
    """Gemini ids Google answers with another model from ``today`` (ISO date), by GEMINI_ROUTED_MODELS.

    Google's catalogue keeps listing them without a word, so this table is the only signal.
    """
    out: dict[str, dict] = {}
    for model in models:
        routed = GEMINI_ROUTED_MODELS.get(model)
        if routed is not None and (routed[1] is None or routed[1] <= today):
            out[model] = {"deprecated": True, "routed_to": routed[0]}
    return out


def _openai_announced_shutdowns(data: list, models: list[str]) -> dict[str, dict]:
    """OpenAI models with a shutdown date announced, which automatic mode moves off now.

    A date already passed is dropped from the list itself; the model stays selectable until then.
    """
    wanted = set(models)
    return {row["id"]: {"deprecated": True} for row in data
            if isinstance(row, dict) and row.get("id") in wanted and row.get("shutdown_date")}


def _mistral_capabilities(data: list[dict], models: list[str]) -> dict[str, dict]:
    """Translate Mistral's declared model capabilities into Phoenix fields."""
    wanted = set(models)
    out: dict[str, dict] = {}
    for row in data:
        model_id = row.get("id")
        declared = row.get("capabilities")
        if model_id not in wanted or not isinstance(declared, dict):
            continue
        caps: dict[str, Any] = {}
        chat = declared.get("completion_chat")
        tools = declared.get("function_calling")
        vision = declared.get("vision")
        if isinstance(chat, bool) and isinstance(tools, bool):
            caps["tools"] = chat and tools
        if isinstance(vision, bool):
            caps["vision"] = vision
        if declared.get("reasoning") is False:
            # A model Mistral declares without reasoning gets no thinking control.
            caps["thinking"] = False
        if row.get("deprecation"):
            # Announced for retirement: automatic mode moves off it now, and the model Mistral
            # names replaces it once the catalogue drops it.
            caps["deprecated"] = True
            replacement = row.get("deprecation_replacement_model")
            if isinstance(replacement, str) and replacement and replacement != model_id:
                caps["replacement"] = replacement
        if caps:
            out[model_id] = caps
    return out


# OpenCode Zen serves one catalogue through several wire formats. Only the
# chat-completions family is reachable by this client, so models Zen documents on
# its Responses, Anthropic-messages, Gemini or typed-decision endpoints are left
# out. Legacy accounts retain their family fallback plus exact qualified
# exceptions; Console requires documented per-model Chat Completions support.
_OPENCODE_OTHER_ENDPOINT_RE = re.compile(
    r"^(?:gpt|grok|claude|gemini|jev|muse|qwen)", re.I,
)
# Mistral AI's model families, whose replies OpenCode forwards in Mistral's content shape.
_MISTRAL_FAMILY_RE = re.compile(r"^(?:mistral|magistral|ministral|devstral|codestral)-", re.I)
_LOGGER = logging.getLogger(__name__)
# Kinds whose reasoning models reject max_tokens (Azure documents the same for its deployments),
# and Qwen and Kimi, which mark it deprecated in favour of max_completion_tokens.
_COMPLETION_TOKEN_KINDS = frozenset({"mimo", "chatgpt", "meta", "azure", "qwen", "kimi"})
# Kinds whose headless closing round keeps its tools and sends tool_choice "none".
_KEEP_TOOLS_ON_FINAL_ROUND_KINDS = frozenset({"openrouter", "infron", "azure"})
# OpenAI's newer models refuse a request whose output allowance runs out, where older ones cut the
# reply short. The options were accepted by then, so a probe reads it as an answer.
_OUTPUT_LIMIT_REFUSAL = re.compile(r"max_tokens or model output limit was reached")


# OpenCode's free models answer only OpenCode's own app; any other client gets
# HTTP 403 FreeTierError, so they are never offered or chosen automatically.
_OPENCODE_FREE_RE = re.compile(r"^big-pickle$|-free$")
# Z.ai models that think by default and keep earlier rounds' reasoning when asked to.
_ZAI_THINKING_MODEL_RE = re.compile(r"^glm-(?:4\.[5-9]|[5-9])", re.I)


def _filter_opencode_models(models: list[str], *, verified_only: bool = False) -> list[str]:
    """Require Console endpoint evidence and preserve qualified legacy exceptions."""
    known_chat = (AGENT_CHAT_OPENCODE_CHAT_MODELS if verified_only
                  else AGENT_CHAT_OPENCODE_LEGACY_CHAT_EXCEPTIONS)
    return sorted(
        m for m in models
        if not _OPENCODE_FREE_RE.search(m)
        and (m in known_chat or (not verified_only and not _OPENCODE_OTHER_ENDPOINT_RE.match(m)
                                 and not _NON_CHAT_MODEL_RE.search(m)))
    )


def _opencode_capabilities(row: Any) -> dict:
    """What an OpenCode catalog row declares: tool use, reasoning levels and the default level."""
    caps = row.get("capabilities") if isinstance(row, dict) else None
    if not isinstance(caps, dict):
        return {}
    out: dict[str, Any] = {}
    tools = caps.get("tools")
    if isinstance(tools, dict) and isinstance(tools.get("supported"), bool):
        out["tools"] = tools["supported"]
    reasoning = caps.get("reasoning")
    efforts = reasoning.get("effort") if isinstance(reasoning, dict) else None
    if isinstance(reasoning, dict) and isinstance(efforts, list):
        levels = [level for level in AGENT_CHAT_EFFORT_LEVEL_ORDER if level in efforts]
        if levels:
            out["effort_levels"] = levels
            default = reasoning.get("default")
            if isinstance(default, dict) and default.get("type") == "effort" and default.get("value") in levels:
                out["thinking_default"] = default["value"]
    return out


def _filter_meta_models(models: list[str]) -> list[str]:
    """Keep Meta's chat models: the Muse Wonder, Spark and Ember text lines, without the data-sharing tier.
    """
    # Meta serves image, voice and segmentation models under the same key, and a `-contributor`
    # model trains on the prompts it receives, which must be an explicit operator choice.
    chat = sorted(m for m in models if m.lower().startswith(("muse-spark", "muse-wonder", "muse-ember"))
                  and "contributor" not in m.lower())
    # A renamed line falls back to every listed id, but never to a model that trains on prompts.
    return chat or sorted(m for m in models if "contributor" not in m.lower())


def _filter_nvidia_models(models: list[str]) -> list[str]:
    """Drop NVIDIA's embedding and reranking models from the dropdown, sorted.

    Falls back to every id if the naming convention changes enough to filter everything out.
    """
    # NVIDIA's catalog advertises no per-model parameters, so tool support cannot be detected and is
    # left to the operator; only ids that provably cannot chat are removed, and the medical, finance,
    # creative-writing and code-completion fine-tunes, which no agent turn suits, and GLiNER's
    # entity extractors.
    chat = sorted(
        m for m in models
        if not _NON_CHAT_MODEL_RE.search(m) and not re.search(
            r"rerank|reward|safety|parse|clip|vila|neva|kosmos|deplot|detector|"
            r"retriever|calibration|riva|palmyra-(?:med|fin|creative)|codellama|starcoder|gliner", m, re.I)
    )
    return chat or sorted(models)


class OpenAICompatProvider:
    """OpenAI-compatible chat/completions, streaming.

    Backs every conversation provider whose definition does not use the Anthropic adapter. Ollama
    differs slightly: the OpenAI path lives under /v1, models come from /api/tags, and older
    endpoints keep a boolean UI fallback until a probe proves reasoning_effort levels. Local Ollama
    is keyless with a user-supplied base URL and is the fragile tool backend (see _parse); Ollama
    Cloud is the same shape at a fixed URL with a Bearer API key.
    """

    # The provider's own sentence for the last refused probe, for the capability check's log.
    probe_error = ""

    def __init__(self, cfg: ProviderConfig) -> None:
        self.cfg = cfg
        self.kind = cfg.kind
        # A closing round keeps the tools and sends tool_choice "none", where the provider or the
        # models behind it require the tools on every request (OpenRouter documents that).
        self.keeps_prefix_on_final_round = cfg.kind in _KEEP_TOOLS_ON_FINAL_ROUND_KINDS
        self.definition = PROVIDER_DEFINITIONS[cfg.kind]
        # Filled by list_models: creation time per listed id, for model selection.
        self.model_created: dict[str, float] = {}
        # Filled by list_models on a local Ollama server: listed models that run on ollama.com.
        self.model_remote: set[str] = set()
        # Filled by list_models on a local server: the software it runs, when its list says so.
        self.server_name: str | None = None

    @property
    def _is_ollama(self) -> bool:
        # Ollama-shaped (local or cloud): drives /v1 chat plus /api/tags metadata.
        return self.definition.ollama is not None

    @property
    def _is_ollama_local(self) -> bool:
        return self.definition.ollama == "local"

    @property
    def _is_ollama_cloud(self) -> bool:
        return self.definition.ollama == "cloud"

    def _chat_url(self) -> str:
        # Ollama exposes the OpenAI shape under /v1; DeepSeek at the root.
        return f"{self.cfg.base_url}/v1/chat/completions" if self._is_ollama \
            else f"{self.cfg.base_url}/chat/completions"

    def _models_url(self) -> str:
        if self.definition.models_shape == "azure" and self.cfg.base_url.endswith(AGENT_CHAT_AZURE_API_PATH):
            return f"{self.cfg.base_url[:-len(AGENT_CHAT_AZURE_API_PATH)]}{AGENT_CHAT_AZURE_DEPLOYMENTS_PATH}"
        if self.definition.models_shape == "cloudflare" and self.cfg.base_url.endswith("/v1"):
            return f"{self.cfg.base_url[:-len('v1')]}{AGENT_CHAT_CLOUDFLARE_MODELS_QUERY}"
        for choice in self.definition.endpoints:
            if choice.base_url == self.cfg.base_url and choice.models_url:
                return choice.models_url
        return f"{self.cfg.base_url}/models"

    async def _bedrock_list(self, session: ClientSession) -> list[str]:
        """The chat models of the account's Region (see _bedrock_models); the stored model when none is read."""
        control = self._models_url().split("/foundation-models", 1)[0]
        try:
            async with session.get(self._models_url(), headers=self._headers(),
                                   timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return self._model_fallback()
                body = await _read_json(resp)
            profiles: list = []
            token = ""
            for _ in range(_MODEL_LIST_MAX_PAGES):
                async with session.get(f"{control}{AGENT_CHAT_BEDROCK_PROFILES_PATH}" + (f"&nextToken={quote(token, safe='')}" if token else ""),
                                       headers=self._headers(), timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                    if resp.status != 200:
                        break
                    page = await _read_json(resp)
                rows = page.get("inferenceProfileSummaries") if isinstance(page, dict) else None
                profiles.extend(rows if isinstance(rows, list) else [])
                following = page.get("nextToken") if isinstance(page, dict) else None
                if not isinstance(following, str) or not following:
                    break
                token = following
        except (ClientError, asyncio.TimeoutError, ValueError):
            return self._model_fallback()
        summaries = body.get("modelSummaries") if isinstance(body, dict) else None
        models, self.model_created = _bedrock_models(summaries, profiles)
        if not models and isinstance(summaries, list) and summaries:
            # The chat filter reads two values AWS does not document; losing them empties the list.
            _LOGGER.warning("Amazon Bedrock listed %d models but none named the OpenAI chat API; "
                            "keeping the account's own model", len(summaries))
        return models or self._model_fallback()

    @property
    def _is_opencode_console(self) -> bool:
        return self.kind == "opencode" and self.cfg.base_url == AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL

    @property
    def _unsupported_model_api(self) -> bool:
        return self._is_opencode_console and self.cfg.model not in AGENT_CHAT_OPENCODE_CHAT_MODELS

    @property
    def _mistral_content(self) -> bool:
        """Whether replies use Mistral's typed content parts; OpenCode's model family decides it."""
        return self.definition.model_filter == "mistral" or (
            self.kind == "opencode" and bool(_MISTRAL_FAMILY_RE.match(self.cfg.model)))

    def _model_fallback(self) -> list[str]:
        return [self.cfg.model] if self.cfg.model and not self._unsupported_model_api else []

    def _headers(self) -> dict:
        # Every keyed backend uses a Bearer header, including Ollama Cloud; only
        # local Ollama is keyless (no auth header).
        h = {"content-type": "application/json"}
        if self.cfg.api_key and self.kind == "azure":
            # Azure documents its key in this header; a bearer token there means a Microsoft Entra ID token.
            h["api-key"] = self.cfg.api_key
        elif self.cfg.api_key and not self._is_ollama_local:
            h["Authorization"] = f"Bearer {self.cfg.api_key}"
        return h

    def format_tools(self, mcp_tools: list[dict]) -> list[dict]:
        out = []
        for t in mcp_tools:
            name, description, schema = _provider_tool(t)
            out.append({"type": "function", "function": {
                "name": name, "description": description, "parameters": schema,
            }})
        return out

    def user_message(self, text: str, images: list[dict[str, str]]) -> dict:
        """The administrator's message with attached images as data-URI content parts."""
        content: list[dict] = []
        for image in images:
            data_uri = f"data:{image['mime_type']};base64,{image['data']}"
            content.append({
                "type": "image_url",
                # Same Mistral difference as tool-result images below.
                "image_url": data_uri if self.definition.model_filter == "mistral" else {"url": data_uri},
            })
        if text:
            content.append({"type": "text", "text": text})
        return {"role": "user", "content": content}

    def append_assistant(self, messages: list[dict], assistant_msg: dict) -> None:
        messages.append(assistant_msg)

    def append_tool_results(self, messages: list[dict], results: list[dict]) -> None:
        parts: list[dict] = []
        for r in results:
            message = {
                "role": "tool",
                "tool_call_id": r["tool_use_id"],
                "name": r.get("tool_name", ""),
                "content": _model_result_text(r, self.cfg.vision is True),
            }
            if self.kind == "groq":
                # Groq answers 400 to a `name` on a message; tool_call_id already
                # carries the link back to the call.
                del message["name"]
            messages.append(message)
            if self.cfg.vision is True and r.get("images"):
                parts.append({
                    "type": "text",
                    "text": f"The tool call {r['tool_use_id']} returned the following image for visual inspection.",
                })
                for image in r["images"]:
                    data_uri = f"data:{image['mime_type']};base64,{image['data']}"
                    parts.append({
                        "type": "image_url",
                        # Mistral takes the URL itself here; OpenAI and the other
                        # compatible APIs take an object containing `url`.
                        "image_url": (
                            data_uri if self.definition.model_filter == "mistral"
                            else {"url": data_uri}
                        ),
                    })
        # Images go in one user message after EVERY tool result: the API requires
        # all of a turn's tool messages to follow its assistant message directly.
        if parts:
            messages.append({"role": "user", "content": parts})

    def _mimo_key_on_other_plan(self) -> bool:
        """Whether a MiMo key's documented prefix names the plan the chosen route is not."""
        if self.kind != "mimo" or not self.cfg.api_key:
            return False
        token_plan_route = str(self.cfg.endpoint_id or "").startswith("token_plan")
        token_plan_key = self.cfg.api_key.startswith(("tp-", "ttp-"))
        return token_plan_route != token_plan_key and (token_plan_key or self.cfg.api_key.startswith("sk-"))

    async def validate(self, session: ClientSession) -> tuple[bool, str]:
        async def _probe() -> tuple[bool, str]:
            if self._is_ollama:
                # Ollama Cloud's model list is public, so only its balance answers for the key.
                path = "/api/balance" if self._is_ollama_cloud else "/api/tags"
                async with session.get(f"{self.cfg.base_url}{path}",
                                       headers=self._headers(), timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                    if resp.status == 200:
                        return True, ""
                    if resp.status in (401, 403):
                        return False, LocalizedReason("API key rejected.", "providerKeyRejected")
                    label = "Ollama Cloud" if self._is_ollama_cloud else "Ollama"
                    return False, LocalizedReason(f"{label} returned HTTP {resp.status}.", "providerNamedHttpStatus", provider=label, status=resp.status)
            async with session.get(self.definition.key_check_url or self._models_url(), headers=self._headers(),
                                   timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status == 200:
                    return True, ""
                if resp.status in (401, 403):
                    if self._mimo_key_on_other_plan():
                        return False, LocalizedReason(
                            "This key belongs to the other MiMo plan. Token Plan keys start with tp- or ttp- and "
                            "work only on a Token Plan route. Pay-as-you-go keys start with sk-.",
                            "providerMimoKeyRouteMismatch")
                    return False, LocalizedReason("API key rejected.", "providerKeyRejected")
                if self.definition.validation_error == "fireworks" and resp.status == 412:
                    return False, LocalizedReason(
                        "Fireworks reports that this account is not active for API inference. "
                        "Check the account status and confirm that billing or free-trial credits "
                        "are activated.",
                        "providerFireworksInactive",
                    )
                if self.kind == "gemini" and resp.status == 400 and _GEMINI_BAD_KEY.search((await _error_body(resp)).lower()):
                    return False, LocalizedReason("API key rejected.", "providerKeyRejected")
                if self.definition.validation_error == "qwen_openai" and resp.status == 404:
                    return False, LocalizedReason(
                        "Qwen returned HTTP 404. Phoenix uses the OpenAI-compatible Chat "
                        "Completions endpoint; enter that Base URL, not the "
                        "Anthropic-compatible /apps/anthropic URL.",
                        "providerQwenWrongEndpoint",
                    )
                return False, LocalizedReason(f"Provider returned HTTP {resp.status}.", "providerHttpStatus", status=resp.status)
        try:
            return await _retry_transient(_probe)
        except ValueError:
            return False, LocalizedReason("Invalid provider connection settings.", "providerSettingsInvalid")
        except (ClientError, asyncio.TimeoutError) as exc:
            if self._is_ollama_local:
                # Newlines are preserved in the panel (the banner uses
                # white-space: pre-line), so keep this as a short lead plus a
                # scannable checklist rather than one dense paragraph.
                return False, LocalizedReason(
                    f"Could not reach Ollama at {self.cfg.base_url}.\n"
                    f"({exc})\n\n"
                    "Phoenix MCP connects from the Home Assistant server, not your browser, so "
                    "Ollama must be reachable from that host:\n"
                    "- Ollama is running and bound to a reachable interface (OLLAMA_HOST=0.0.0.0).\n"
                    "- The firewall allows the Ollama port (default 11434).\n"
                    "- 'localhost' here means the HA server, not your PC.",
                    "providerOllamaUnreachable", url=self.cfg.base_url, detail=str(exc),
                )
            if self.kind == "local_openai":
                return False, LocalizedReason(
                    f"Could not reach the server at {self.cfg.base_url}.\n"
                    f"({exc})\n\n"
                    "Phoenix MCP connects from the Home Assistant server, not your browser, so "
                    "the server must be reachable from that host:\n"
                    "- The server is running and listening on a reachable address, not only 127.0.0.1.\n"
                    "- The firewall allows the server's port.\n"
                    "- 'localhost' here means the HA server, not your PC.",
                    "providerLocalServerUnreachable", url=self.cfg.base_url, detail=str(exc),
                )
            if self._is_ollama_cloud:
                return False, LocalizedReason(f"Could not reach Ollama Cloud at {self.cfg.base_url}. ({exc})", "providerOllamaCloudUnreachable", url=self.cfg.base_url, detail=str(exc))
            return False, LocalizedReason(f"Could not reach the provider: {exc}", "providerUnreachable", detail=str(exc))

    @_bounded_catalog
    async def list_models(self, session: ClientSession) -> list[str]:
        if self.definition.models_shape == "bedrock":
            return await self._bedrock_list(session)
        try:
            if self._is_ollama:
                async with session.get(f"{self.cfg.base_url}/api/tags",
                                       headers=self._headers(), timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                    if resp.status != 200:
                        return []
                    body = await _read_json(resp)
                self.model_created = _created_map(body.get("models", []))
                if self._is_ollama_local:
                    self.model_remote = _ollama_remote_models(body.get("models", []))
                return [m.get("name") or m.get("model") for m in body.get("models", [])
                        if (m.get("name") or m.get("model"))]
            async with session.get(self._models_url(), headers=self._headers(),
                                   timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return self._model_fallback()
                body = await _read_json(resp)
            data = (
                body if self.definition.models_shape == "list" and isinstance(body, list)
                else body.get("result", []) if self.definition.models_shape == "cloudflare" and isinstance(body, dict)
                else body.get("data", []) if isinstance(body, dict)
                else []
            )
            if self.definition.models_shape == "cloudflare":
                return _filter_cloudflare_models(data if isinstance(data, list) else []) or self._model_fallback()
            if self.definition.models_shape == "azure":
                models, self.model_created = _azure_deployments(data, await self._azure_catalog(session))
                # A deployment's name is free text; the model it runs decides its API (Responses or Chat).
                self._azure_models = {row["id"]: row["model"] for row in (data if isinstance(data, list) else [])
                                      if isinstance(row, dict) and row.get("id") in models
                                      and isinstance(row.get("model"), str) and row["model"]}
                return models or self._model_fallback()
            if self.definition.model_filter == "opencode":
                # Both routes list embedding, speech, video and image models beside the chat ones,
                # and type each row.
                data = [row for row in (data if isinstance(data, list) else []) if isinstance(row, dict)
                        and isinstance(row.get("id"), str) and row["id"]
                        and (not isinstance(row.get("type"), str) or row["type"] == "chat")]
                self._opencode_rows = {row["id"]: row for row in data}
            data = [row for row in data if not _is_expired(row)]
            self.model_created = _created_map(data)
            if self.definition.model_filter == "openrouter":
                return _filter_openrouter_models(data) or ([self.cfg.model] if self.cfg.model else [])
            if self.definition.model_filter == "infron":
                return _filter_infron_models(data) or ([self.cfg.model] if self.cfg.model else [])
            if self.definition.model_filter == "mistral":
                return _filter_mistral_models(data)
            if self.definition.model_filter in ("mimo", "tencent"):
                # These catalogs include non-chat products. Never restore a
                # configured model after the catalog explicitly excluded it.
                return sorted(
                    row["id"] for row in data
                    if isinstance(row, dict) and isinstance(row.get("id"), str)
                    and row["id"] and not _NON_CHAT_MODEL_RE.search(row["id"])
                    and not re.search(r"(?:^|[-/])(?:asr|video)(?:[-/]|$)", row["id"], re.I)
                    and (self.kind != "tencent" or row.get("status") == "online")
                )
            if self.definition.model_filter == "nvidia":
                # A row that names the endpoints it serves without chat completions cannot chat:
                # NVIDIA's decision models name only /v1/decisions and /v1/systemone.
                data = [row for row in data if not isinstance(row.get("supported_endpoints"), list)
                        or "/v1/chat/completions" in row["supported_endpoints"]]
            models = [m["id"] for m in data if m.get("id")]
            if self.definition.model_filter == "openai":
                models = _filter_chatgpt_models(models)
            elif self.definition.model_filter == "gemini":
                models = _filter_gemini_models(models)
            elif self.definition.model_filter == "nvidia":
                models = _filter_nvidia_models(models)
            elif self.definition.model_filter == "together":
                return _filter_together_models(data)
            elif self.definition.model_filter == "opencode":
                return _filter_opencode_models(models, verified_only=self._is_opencode_console)
            elif self.definition.model_filter == "meta":
                models = _filter_meta_models(models)
            elif self.definition.model_filter == "chat":
                models = _filter_generic_chat_models(models)
            elif self.definition.model_filter == "local":
                models = _filter_local_models(models)
                chat = await self._native_chat_models(session)
                owners = {row["owned_by"] for row in data if isinstance(row, dict) and isinstance(row.get("owned_by"), str)}
                if chat is not None:
                    models = [m for m in models if m in chat]
                    self.server_name = AGENT_CHAT_LOCAL_NATIVE_SERVER
                elif len(owners) == 1 and (owner := owners.pop()) in AGENT_CHAT_LOCAL_SERVER_OWNERS:
                    self.server_name = AGENT_CHAT_LOCAL_SERVER_OWNERS[owner]
            return models or ([self.cfg.model] if self.cfg.model else [])
        except (ClientError, asyncio.TimeoutError, ValueError):
            return self._model_fallback()

    async def _azure_catalog(self, session: ClientSession) -> list | None:
        """Azure's model catalog rows, which say what each model can do; None when it gives none."""
        try:
            async with session.get(f"{self.cfg.base_url}/models", headers=self._headers(),
                                   timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return None
                body = await _read_json(resp)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return None
        rows = body.get("data") if isinstance(body, dict) else None
        return rows if isinstance(rows, list) else None

    async def _native_chat_models(self, session: ClientSession) -> set[str] | None:
        """The models a Bionic server types as language models; None when the server has no such list.

        Its OpenAI list also names the voice and embedding models it bundles for itself, which cannot chat.
        """
        rows = await self._native_rows(session)
        return {row["key"] for row in rows if row["type"] == "llm"} if rows is not None else None

    async def _server_props(self, session: ClientSession) -> dict | None:
        """llama.cpp's report on its loaded model; None when the server has none."""
        if not self.cfg.base_url.endswith("/v1"):
            return None
        url = f"{self.cfg.base_url[:-len('/v1')]}{AGENT_CHAT_LOCAL_PROPS_PATH}"
        try:
            async with session.get(url, headers=self._headers(), timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return None
                body = await _read_json(resp)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return None
        return body if isinstance(body, dict) else None

    async def _native_rows(self, session: ClientSession) -> list[dict] | None:
        """Bionic's typed model rows (each with a string key and type); None when it has none."""
        if not self.cfg.base_url.endswith("/v1"):
            return None
        url = f"{self.cfg.base_url[:-len('/v1')]}{AGENT_CHAT_LOCAL_NATIVE_MODELS_PATH}"
        try:
            async with session.get(url, headers=self._headers(), timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return None
                body = await _read_json(resp)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return None
        rows = body.get("models") if isinstance(body, dict) else None
        typed = [row for row in rows or [] if isinstance(row, dict)
                 and isinstance(row.get("key"), str) and isinstance(row.get("type"), str)]
        return typed or None

    async def probe_image(self, session: ClientSession, image: str, question: str) -> tuple[int | None, str]:
        """Status and reply text for one question about an attached PNG (see async_probe_vision)."""
        if self._unsupported_model_api:
            return 400, ""
        token_limit = "max_completion_tokens" if self.kind in _COMPLETION_TOKEN_KINDS else "max_tokens"
        body: dict = {"model": self.cfg.model, token_limit: AGENT_CHAT_PROBE_IMAGE_MAX_TOKENS, "stream": False,
                      "messages": [self.user_message(question, [{"mime_type": "image/png", "data": image}])]}
        if self.definition.reasoning == "deepseek":
            # A DeepSeek reasoning model can spend the whole allowance thinking
            # about an image it cannot see and return no answer; it has an off switch.
            body["thinking"] = {"type": "disabled"}
        elif self.definition.reasoning in ("gemini", "meta"):
            # Gemini 4 and Muse Wonder and Ember think at length by default, which could use the
            # whole allowance; their lowest level every model accepts keeps room for the answer.
            body["reasoning_effort"] = "low" if self.definition.reasoning == "gemini" else "minimal"
        try:
            async with session.post(self._chat_url(), headers=self._headers(), json=body,
                                    timeout=_IMAGE_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return resp.status, _parse_provider_error(await _error_body(resp))[0]
                data = await _read_json(resp)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return None, ""
        choices = data.get("choices") if isinstance(data, dict) else None
        message = choices[0].get("message") if isinstance(choices, list) and choices and isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content
                              if isinstance(part, dict) and isinstance(part.get("text"), str))
        return 200, content if isinstance(content, str) else ""

    async def probe_reasoning(self, session: ClientSession, effort: str) -> tuple[int | None, bool]:
        """Status for a small question at this effort, and whether the model visibly reasoned."""
        return await self.probe_thinking(session, {"reasoning": {"effort": effort}})

    async def probe_thinking(self, session: ClientSession, extra: dict) -> tuple[int | None, bool]:
        """Status for a small question carrying `extra`, and whether the model visibly reasoned."""
        body = {
            "model": self.cfg.model, "max_tokens": AGENT_CHAT_REASONING_PROBE_MAX_TOKENS, "stream": False,
            "messages": [{"role": "user", "content": "What is 17 times 23? Answer with the number."}],
            **extra,
        }
        try:
            async with session.post(self._chat_url(), headers=self._headers(), json=body,
                                    timeout=_IMAGE_PROBE_TIMEOUT, allow_redirects=False) as resp:
                if resp.status != 200:
                    return resp.status, False
                return 200, _reasoned(await _read_json(resp))
        except (ClientError, asyncio.TimeoutError, ValueError):
            return None, False

    async def probe_option(self, session: ClientSession, extra: dict) -> int | None:
        """HTTP status for the smallest possible completion carrying `extra`.

        None when the provider could not be reached at all, which is not an
        answer about the option and must not be recorded as one.
        """
        if self._unsupported_model_api:
            return 400
        # OpenAI's reasoning models reject max_tokens, and Meta deprecates it.
        token_limit = "max_completion_tokens" if self.kind in _COMPLETION_TOKEN_KINDS else "max_tokens"
        # DashScope's stream-only models refuse a non-streamed call outright,
        # which would read as a refused control; only the status matters here.
        body = {"model": self.cfg.model, token_limit: 1, "stream": self.kind == "qwen",
                "messages": [{"role": "user", "content": "hi"}], **extra}
        try:
            async with session.post(self._chat_url(), headers=self._headers(), json=body,
                                    timeout=_PROBE_TIMEOUT, allow_redirects=False) as resp:
                self.probe_error = ""
                if resp.status in _REFUSAL_STATUSES:
                    detail = await _error_body(resp)
                    if _OUTPUT_LIMIT_REFUSAL.search(detail):
                        # OpenAI documents neither this refusal nor a code for it, so a log line makes a
                        # rewording visible: the check would otherwise read the model as answering nothing.
                        _LOGGER.debug("Read an output-limit refusal from %s as an answer", self.kind)
                        return 200
                    self.probe_error = _parse_provider_error(detail)[0][:200]
                return resp.status
        except (ClientError, asyncio.TimeoutError):
            return None

    async def list_model_capabilities(
        self, session: ClientSession, models: list[str],
    ) -> dict[str, dict]:
        """What each model declares it accepts; empty when the provider says nothing.

        Empty means "declared nothing", never "supports nothing", or a failed lookup would strip a
        working model's controls.
        """
        # OpenRouter, Infron, Mistral and Ollama report this; Z.ai, Qwen and MiMo are credited with thinking
        # from their reasoning style. Other backends list only an id and an owner, so the shipped
        # capability table stays and probing is a separate step.
        try:
            if self._is_ollama:
                return await _ollama_capabilities(
                    session, self.cfg.base_url, self._headers(), models)
            if self.definition.model_filter == "local":
                rows = await self._native_rows(session)
                if rows is not None:
                    return {model: row for model, row in _bionic_capabilities(rows).items() if model in models}
                if len(models) == 1:
                    found = _llamacpp_capabilities(await self._server_props(session))
                    return {models[0]: found} if found else {}
                return {}
            if self.definition.model_filter in ("openrouter", "infron"):
                async with session.get(
                    f"{self.cfg.base_url}/models", headers=self._headers(),
                    timeout=_PROBE_TIMEOUT, allow_redirects=False,
                ) as resp:
                    if resp.status != 200:
                        return {}
                    body = await _read_json(resp)
                if self.definition.model_filter == "infron":
                    return _infron_capabilities(body.get("data", []))
                return _openrouter_capabilities(body.get("data", []))
            if self.definition.model_filter == "mistral":
                async with session.get(
                    f"{self.cfg.base_url}/models", headers=self._headers(),
                    timeout=_PROBE_TIMEOUT, allow_redirects=False,
                ) as resp:
                    if resp.status != 200:
                        return {}
                    body = await _read_json(resp)
                return _mistral_capabilities(body.get("data", []), models)
            if self.definition.reasoning in ("zai", "qwen", "mimo"):
                return {model: {"thinking": True} for model in models}
            if self.definition.model_filter == "gemini":
                return _gemini_routed_capabilities(models, time.strftime("%Y-%m-%d", time.gmtime()))
            if self.definition.model_filter == "opencode":
                if getattr(self, "_opencode_rows", None) is None:
                    await self.list_models(session)
                listed: dict = getattr(self, "_opencode_rows", None) or {}
                return {model: found for model in models if (found := _opencode_capabilities(listed.get(model)))}
            if self.definition.models_shape == "azure":
                if getattr(self, "_azure_models", None) is None:
                    await self.list_models(session)
                deployed: dict = getattr(self, "_azure_models", None) or {}
                return {name: {"deployment_model": deployed[name]} for name in models if name in deployed}
            if self.kind == "kimi":
                # Kept after the listing drops an id, so a stored one still finds its replacement.
                return {model: {"deprecated": True, "replacement": replacement}
                        for model, replacement in KIMI_RETIRING_MODELS.items()}
            if self.kind == "chatgpt":
                async with session.get(
                    f"{self.cfg.base_url}/models", headers=self._headers(),
                    timeout=_PROBE_TIMEOUT, allow_redirects=False,
                ) as resp:
                    if resp.status != 200:
                        return {}
                    body = await _read_json(resp)
                return _openai_announced_shutdowns(body.get("data", []), models)
        except (ClientError, asyncio.TimeoutError, ValueError, AttributeError, KeyError, TypeError):
            return {}
        return {}

    async def stream_turn(
        self, session: ClientSession, *, system_prompt: str, messages: list[dict],
        tools: list[dict], options: dict,
    ) -> AsyncIterator[dict]:
        # OpenAI shape carries the system prompt as the first message.
        if self._unsupported_model_api:
            yield _norm(EV_ERROR, status=0, code="model_api_unsupported",
                        message="This model is not qualified for OpenCode Chat Completions.", retryable=False)
            return
        full_messages = [{"role": "system", "content": system_prompt}, *messages]
        if (field := _REPLAY_REASONING_FIELDS.get(self.kind)) is not None:
            full_messages = [_renamed_reasoning(message, field) for message in full_messages]
        body: dict = {
            "model": self.cfg.model,
            "messages": full_messages,
            "stream": True,
        }
        if tools:
            # An empty array is not a valid tools value on every compatible API; a round with none
            # (a headless closing round) leaves the field out.
            body["tools"] = tools
            if options.get("tool_choice") == "none":
                body["tool_choice"] = "none"
        if self.definition.include_usage:
            body["stream_options"] = {"include_usage": True}
        if not tools:
            body |= reply_format_body(self.definition.json_mode, "openai", options)
        thinking = options.get("thinking")
        effort = options.get("effort")
        # Map the panel's thinking selection to each backend's real API knob:
        #   DeepSeek: a thinking on/off toggle + reasoning_effort (low/high/max,
        #     default high; xhigh maps to max). Thinking mode ignores temperature,
        #     so it is dropped while thinking is on.
        #   OpenAI reasoning models: reasoning_effort only (none/minimal/low/
        #     medium/high; none disables it), and they reject a custom temperature.
        #   Ollama: reasoning_effort on its OpenAI-compatible endpoint. Older
        #     servers that do not validate levels never establish effort_levels,
        #     so the panel keeps its boolean fallback. Off maps to `none`; on with
        #     no established level omits the field and uses the model's default.
        thinking_on = False
        reasoning_model = False
        if self.definition.reasoning == "deepseek":
            if thinking is None and effort:
                # The panel sends a level alone once Check options has listed DeepSeek's
                # documented "none": that level is Off, and any other turns thinking on.
                thinking = effort != "none"
            if thinking is not None:
                body["thinking"] = {"type": "enabled" if thinking else "disabled"}
                thinking_on = bool(thinking)
            if thinking_on and effort and effort != "none":
                # TOP-LEVEL: a deliberately INVALID value here answers 400, so
                # the field is parsed and validated rather than ignored. It is a
                # standard OpenAI parameter, which is why it sits beside
                # `thinking` rather than inside it; DeepSeek's own samples pass
                # `thinking` through extra_body and leave this one a normal
                # argument.
                #
                # The model's replies cannot show whether it worked: reasoning
                # output appears or does not at any effort level, run to run.
                # Only the invalid-value probe settles it.
                body["reasoning_effort"] = effort
            # With thinking off, DeepSeek's 8K default can truncate a large tool
            # call mid-JSON; with thinking on (its default) the defaults are
            # larger than any cap Phoenix would set. See provider_constants.py.
            if thinking is False:
                body["max_tokens"] = AGENT_CHAT_DEEPSEEK_MAX_TOKENS
        elif self.definition.reasoning == "effort":
            # xAI (and OpenAI's Chat Completions, which serves probes only; turns
            # go through OpenAIResponsesProvider) take a top-level
            # reasoning_effort; sending it marks a reasoning turn (skip
            # temperature). A model that does not accept the level returns a
            # clean error.
            if effort:
                body["reasoning_effort"] = effort
                reasoning_model = True
        elif self.definition.reasoning == "gemini":
            # Gemini's OpenAI-compatible endpoint maps reasoning_effort to Gemini's
            # thinking_level (minimal/low/medium/high). Google strongly recommends
            # NOT setting temperature on Gemini 3 (reasoning is tuned for the
            # default), so Phoenix MCP never sends it for Gemini.
            if effort:
                body["reasoning_effort"] = effort
        elif self.definition.reasoning == "kimi":
            # Kimi splits the knob by model family, so the two fields are emitted
            # independently rather than as an if/else: K3 takes reasoning_effort
            # (low/high/max, default max) and cannot turn reasoning off, while K2.x
            # takes DeepSeek's thinking object and has no effort levels. The panel
            # offers only the one its selected model accepts, and a headless turn
            # (no options at all) sends neither and gets the model's own default.
            if thinking is not None:
                body["thinking"] = {"type": "enabled" if thinking else "disabled"}
            if effort:
                body["reasoning_effort"] = effort
        elif self.definition.reasoning == "probed_effort":
            # Aggregators: one key fronting many vendors' models. One fixed
            # control cannot fit every model behind the key, so capabilities are
            # established PER MODEL; otherwise a reasoning model reached through
            # an aggregator would silently lose its reasoning while the same
            # model reached directly kept it.
            #
            # Which field carries it is not assumed either. Both speak the
            # OpenAI shape, so `reasoning_effort` is the candidate, and the probe
            # is what confirms it: if the aggregator does not validate the field,
            # no levels are established, the panel offers none, and this branch
            # never fires. The wrong guess costs nothing. OpenRouter's nested
            # `reasoning` object carries every level its catalog lists, max
            # included, which its top-level reasoning_effort does not. Infron
            # documents only the nested form.
            if effort and self.kind in ("openrouter", "infron"):
                body["reasoning"] = {"effort": effort}
            elif effort:
                body["reasoning_effort"] = effort
            elif thinking is False and self.kind == "local_openai":
                # An on/off model on a local server: its off method turns it off, and on is its default.
                method = self.cfg.thinking_off if self.cfg.thinking_off in AGENT_CHAT_LOCAL_THINKING_OFF_METHODS else ""
                body.update(local_thinking_off(method))
        elif self.definition.reasoning == "meta":
            # Meta's Model API takes a top-level reasoning_effort (minimal/low/
            # medium/high/xhigh; "none" is rejected by Muse Spark, which always
            # reasons, so the panel never offers an off state). Meta tunes the model
            # for its default temperature, so Phoenix MCP does not send one.
            if effort:
                body["reasoning_effort"] = effort
        elif self.definition.reasoning == "mistral":
            # Mistral Small latest and Medium 3.5 accept `none` and `high`.
            # The panel only offers this control for those documented models.
            if effort:
                body["reasoning_effort"] = effort
        elif self.definition.reasoning == "zai":
            # GLM-5.2 and later take reasoning_effort (default max) beside the
            # thinking switch; "none" there means thinking off.
            if effort == "none":
                thinking = False
            elif effort:
                body["reasoning_effort"] = effort
            if thinking is None and (effort or (tools and _ZAI_THINKING_MODEL_RE.match(self.cfg.model or ""))):
                # A level alone (the panel's shape for GLM 5.2 and later) or a tool turn with
                # no choice at all (Voice, AI Task) means the model's default, which is on.
                thinking = True
            if thinking is not None:
                body["thinking"] = {"type": "enabled" if thinking else "disabled"}
                if thinking and tools:
                    # Preserved thinking: keep earlier rounds' reasoning_content
                    # (replayed below) instead of discarding it. It is off by
                    # default on the standard API and lives inside `thinking`.
                    body["thinking"]["clear_thinking"] = False
            if tools:
                body["tool_stream"] = True
        elif self.definition.reasoning == "mimo":
            if thinking is not None:
                body["thinking"] = {"type": "enabled" if thinking else "disabled"}
        elif self.definition.reasoning == "qwen":
            if thinking is not None:
                body["enable_thinking"] = bool(thinking)
        elif self.definition.reasoning == "ollama":
            if effort:
                body["reasoning_effort"] = effort
            elif thinking is False:
                body["reasoning_effort"] = "none"
            elif thinking is True:
                # On for a model without levels: Ollama reads any recognised level
                # as `think: true`, and nothing at all as the model's default,
                # which is off for some.
                body["reasoning_effort"] = "high"
        temp = options.get("temperature")
        skip_temp = (
            (self.definition.reasoning == "deepseek" and thinking_on)
            or reasoning_model
            or self.definition.reasoning == "gemini"
            # Only Kimi's legacy moonshot-v1 models accept temperature, and those
            # have no reasoning control at all: a thinking or effort selection
            # therefore means a kimi-k* model, which rejects the field.
            or (self.definition.reasoning == "kimi" and (thinking is not None or bool(effort)))
            or self.definition.reasoning == "meta"
            or (self.definition.reasoning in ("zai", "qwen", "mimo") and thinking is True)
        )
        if temp is not None and not skip_temp:
            try:
                body["temperature"] = float(temp)
            except (TypeError, ValueError):
                pass
            # Mistral treats temperature 0 as greedy sampling and refuses it unless
            # top_p is 1; the refusal names only top_p, so it cannot be learned.
            if self._mistral_content and body.get("temperature") == 0:
                body["top_p"] = 1
        if self.kind == "nvidia":
            body["max_tokens"] = AGENT_CHAT_NVIDIA_MAX_TOKENS
            # NVIDIA reports usage only when asked; a model whose schema refuses the field drops it.
            body["stream_options"] = {"include_usage": True}
        show_thinking = bool(options.get("show_thinking"))
        # A local Ollama server silently drops the start of a prompt longer than the
        # context it loaded the model with: the system prompt and tool rules first.
        prompt_tokens = (_estimated_prompt_tokens(body) if self._is_ollama_local else 0)
        loaded = await self._prompt_context(session) if prompt_tokens else None
        if (problem := _ollama_context_problem(prompt_tokens, loaded)) is not None:
            yield problem
            return
        try:
            for _attempt in range(3):
                async with session.post(self._chat_url(), headers=self._headers(), json=body,
                                        timeout=_LOCAL_CHAT_TIMEOUT if self._local else _CHAT_TIMEOUT,
                                        allow_redirects=False) as resp:
                    if resp.status != 200:
                        text = await _error_body(resp)
                        msg = _parse_provider_error(text)[0]
                        if reply_format_refused(resp.status, msg, "response_format" in body):
                            # A model or server without this JSON mode answers the plain request.
                            drop_reply_format(body)
                            continue
                        if (self.kind == "nvidia" and resp.status in _REFUSAL_STATUSES
                                and "max_tokens" in msg.lower() and "max_tokens" in body):
                            # This model's range is below Phoenix's cap: use its own default.
                            body.pop("max_tokens", None)
                            continue
                        if (self.kind == "nvidia" and resp.status in _REFUSAL_STATUSES
                                and ("stream_options" in msg.lower() or "include_usage" in msg.lower())
                                and "stream_options" in body):
                            # This model's schema takes no usage request: the turn goes on without usage.
                            body.pop("stream_options", None)
                            continue
                        # Ollama commonly 500s on an unknown/hallucinated tool name.
                        code = _http_failure_code(resp.status, "ollama_backend" if self._is_ollama else "upstream")
                        retryable = resp.status in _RETRYABLE_STATUSES
                        rate_limit = _rate_limit_headers(
                            resp.headers,
                            _MISTRAL_RATE_LIMIT_HEADER_FIELDS if self.definition.model_filter == "mistral"
                            else _RETRY_AFTER_HEADER_FIELDS,
                        ) if resp.status in (429, 503, 529) else {}
                        extra: dict[str, Any] = {}
                        if self.definition.model_filter == "mistral" and resp.status == 429:
                            rate_limit = _mistral_window_wait(rate_limit)
                            if rate_limit.get("requests_minute_limit") == 0:
                                # No requests at all on this plan: waiting changes nothing.
                                retryable = False
                        if (limit := _azure_minute_limit(self.kind, resp.status, resp.headers,
                                                         _estimated_prompt_tokens(body))) is not None:
                            code, retryable = "deployment_over_minute_limit", False
                            extra["message_params"] = {"limit": limit, "needed": _estimated_prompt_tokens(body)}
                        yield _http_failure(self.kind, resp.status, text, code=code, retryable=retryable,
                                            api_key=self.cfg.api_key, refused=_refused_option(resp.status, msg, body),
                                            **({"rate_limit": rate_limit} if rate_limit else {}), **extra)
                        return
                    checked = not prompt_tokens or loaded is not None
                    async for ev in self._parse(resp, show_thinking):
                        if not checked and ev.get("type") in (EV_TOOL, EV_DONE, EV_INVALID_TOOLS):
                            # The model was loaded by this request: now its context is
                            # known, and no call from a cut-off prompt may run.
                            checked = True
                            problem = _ollama_context_problem(prompt_tokens, await self._loaded_context(session))
                            if problem is not None:
                                yield problem
                                return
                        yield ev
                    return
        except SilentStreamError as err:
            yield _silent_stream_error(err.seconds)
        except SocketTimeoutError:
            # aiohttp's own read bound: the session's, which is the first-data wait for a local server.
            yield _silent_stream_error(AGENT_CHAT_LOCAL_FIRST_DATA_SECONDS) if self._local else _silent_stream_error()
        except (ClientError, asyncio.TimeoutError):
            yield _norm(EV_ERROR, status=0, code="network", message="Provider connection failed.", retryable=True)

    @property
    def _local(self) -> bool:
        """Whether a server the operator runs answers: it may start its reply late."""
        return self.kind in AGENT_CHAT_LOCAL_SERVER_KINDS

    async def _prompt_context(self, session: ClientSession) -> int | None:
        """The context a local Ollama server will run Phoenix's request with, or None when unknown.

        Its OpenAI-compatible endpoint cannot set one, so the model runs at the server's serving
        context (`serving_context_length` from /api/show, undocumented), whatever context another
        client loaded it with. Without that field, the loaded context from /api/ps stands in.
        """
        try:
            async with session.post(f"{self.cfg.base_url}/api/show", headers=self._headers(),
                                    json={"model": self.cfg.model}, timeout=_PROBE_TIMEOUT,
                                    allow_redirects=False) as resp:
                data = await _read_json(resp) if resp.status == 200 else None
        except (ClientError, asyncio.TimeoutError, ValueError):
            data = None
        serving = data.get("serving_context_length") if isinstance(data, dict) else None
        if type(serving) is int and serving > 0:
            return serving
        return await self._loaded_context(session)

    async def _loaded_context(self, session: ClientSession) -> int | None:
        """The context length a local Ollama server loaded this model with, or None.

        Read from /api/ps, which lists only loaded models; None when the model is
        not loaded or the server does not say, so nothing is refused on a guess.
        """
        try:
            async with session.get(f"{self.cfg.base_url}/api/ps", timeout=_PROBE_TIMEOUT,
                                   allow_redirects=False) as resp:
                if resp.status != 200:
                    return None
                data = await _read_json(resp)
        except (ClientError, asyncio.TimeoutError, ValueError):
            return None
        for row in data.get("models") or [] if isinstance(data, dict) else []:
            if isinstance(row, dict) and self.cfg.model in (row.get("name"), row.get("model")):
                length = row.get("context_length")
                return length if type(length) is int and length > 0 else None
        return None

    @_total_provider_response
    async def _parse(self, resp: Any, show_thinking: bool) -> AsyncIterator[dict]:
        stream = _ChatStream(self.definition.tool_stream == "gemini", self.kind)
        async for line in _sse_lines(resp, AGENT_CHAT_LOCAL_FIRST_DATA_SECONDS if self._local else None):
            payload = _sse_payload(line, self.kind)
            if not payload:
                continue
            if payload == "[DONE]":
                break
            for event in self._chunk_events(_provider_object(payload, self.kind), stream, show_thinking):
                yield event
        _settle_finish(stream)
        # Flush any held-back tail from the think splitter.
        for event in _segment_events(stream.think.flush(), stream, show_thinking):
            yield event
        assistant_tool_calls, parsed_tools, checked, bad = _checked_tool_calls(stream)
        assistant_msg = self._assistant_message(stream, assistant_tool_calls)
        if bad:
            yield _bad_tool_call_event(stream, assistant_msg, assistant_tool_calls, checked)
            return
        _refuse_unusable_end(stream, parsed_tools)
        for tool_call in parsed_tools:
            yield _norm(EV_TOOL, id=tool_call["id"], name=tool_call["name"],
                        input=tool_call["input"])
        yield _norm(EV_DONE, stop_reason=_norm_stop(stream.finish), assistant_msg=assistant_msg)

    def _chunk_events(self, chunk: dict, stream: _ChatStream, show_thinking: bool) -> Iterator[dict]:
        """Fold one stream chunk into `stream`, yielding its events in the order they apply."""
        usage = _usage_event(chunk, total_counts_output=self.kind == "gemini")
        if usage is not None and self.kind == "cloudflare":
            usage = _raised_usage(usage, stream)
        if usage is not None:
            yield usage
        picked = _chunk_choice(chunk, self.kind)
        if picked is None:
            return
        choice, delta = picked
        thinking = self._kept_reasoning(delta, stream, show_thinking)
        if thinking is not None:
            yield thinking
        yield from self._content_events(delta, stream, show_thinking)
        _merge_tool_fragments(delta, stream)
        # A failure, once reported, stays: a later chunk cannot turn it into a clean end.
        if choice.get("finish_reason") and stream.finish not in _FINISH_FAILURES:
            stream.finish = choice["finish_reason"]
            stream.saw_finish = True

    def _kept_reasoning(self, delta: dict, stream: _ChatStream, show_thinking: bool) -> dict | None:
        """Retain the reasoning this provider needs back; the thinking event to show, or None."""
        # Retain protocol-required reasoning even when its display is hidden.
        # Ollama's reasoning field remains display-only.
        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if reasoning is not None and not isinstance(reasoning, str):
            raise _ProviderResponseError()
        if self.kind in ("openrouter", "infron") and isinstance(delta.get("reasoning_details"), list):
            stream.reasoning_details.extend(d for d in delta["reasoning_details"] if isinstance(d, dict))
        if reasoning and self.kind in _REPLAY_REASONING_KINDS:
            stream.replay_reasoning_parts.append(str(reasoning))
        if reasoning and show_thinking:
            return _norm(EV_THINKING, text=reasoning)
        return None

    def _content_events(self, delta: dict, stream: _ChatStream, show_thinking: bool) -> Iterator[dict]:
        """Refuse a content of the wrong shape, else fold it in and yield what it shows."""
        content = delta.get("content")
        if content is not None and not isinstance(content, str) and not (
            self._mistral_content and isinstance(content, list)
        ):
            raise _ProviderResponseError()
        if self._mistral_content and isinstance(content, list):
            yield from _mistral_block_events(content, stream, show_thinking)
        elif self._mistral_content and isinstance(content, str) \
                and content and stream.mistral_content_parts:
            # Mistral may switch from structured ThinkChunk content to
            # ordinary string deltas for the answer. Materialize those as
            # TextChunk content after the retained thinking blocks.
            stream.text_parts.append(content)
            _extend_mistral_text(stream, content)
            yield _norm(EV_TEXT, text=content)
        elif isinstance(content, str) and content:
            yield from _segment_events(stream.think.feed(content), stream, show_thinking)

    def _assistant_message(self, stream: _ChatStream, assistant_tool_calls: list[dict]) -> dict:
        """The assistant message that goes back to the provider on the next turn."""
        # Use "" (not None) for a tool-only reply: a null content serializes to
        # JSON null, which Ollama's OpenAI-compatible endpoint rejects on the next
        # turn ("invalid message content type: <nil>"). An empty string is valid
        # for OpenAI/DeepSeek/Gemini too, so this is safe across all of them.
        answer_text = "".join(stream.text_parts)
        for block, parts in stream.mistral_text_runs:
            block["text"] = "".join(parts)
        stream.mistral_text_runs.clear()
        if self._mistral_content and stream.mistral_content_parts:
            assistant_content: str | list[dict] = stream.mistral_content_parts
        else:
            assistant_content = answer_text
        assistant_msg: dict = {"role": "assistant", "content": assistant_content}
        if stream.replay_reasoning_parts:
            assistant_msg["reasoning_content"] = "".join(stream.replay_reasoning_parts)
        if stream.reasoning_details:
            assistant_msg["reasoning_details"] = stream.reasoning_details
        if assistant_tool_calls:
            assistant_msg["tool_calls"] = assistant_tool_calls
        return assistant_msg


# (id, name, parsed arguments or None, model-facing JSON error or None).
_CheckedCall = tuple[Any, Any, Any, str | None]


class _ChatStream:
    """What one Chat Completions stream has accumulated so far."""

    def __init__(self, gemini: bool, kind: str = "") -> None:
        self.kind = kind
        self.text_parts: list[str] = []
        # The providers in _REPLAY_REASONING_KINDS retain reasoning_content verbatim
        # with the assistant tool call on the next round. Other compatible
        # providers use this field for display only, so retention is
        # profile-controlled.
        self.replay_reasoning_parts: list[str] = []
        # OpenRouter requires its structured `reasoning_details` array to be sent
        # back unmodified, in order, across tool calls (encrypted and summarised
        # reasoning cannot be rebuilt from text).
        self.reasoning_details: list = []
        # Mistral emits reasoning as structured ThinkChunk content. Unlike the
        # display-only reasoning fields used by other compatible APIs, Mistral
        # requires these chunks to be replayed in the assistant message on the
        # next turn, even when verbose output is hidden in Phoenix.
        self.mistral_content_parts: list[dict] = []
        # A text block of mistral_content_parts still growing, with its pieces, joined once at
        # the end so a long answer is not copied on every delta.
        self.mistral_text_runs: list[tuple[dict, list[str]]] = []
        # tool calls accumulated by index: {index: {"id","name","args": _ArgumentText}}
        self.calls: dict[int, dict] = {}
        # Gemini's compatibility layer deviates from OpenAI streaming for tool
        # calls (see _ArgumentText.merge_whole and _gemini_tool_slot).
        self.gemini = gemini
        self.parse_budget = _ParseBudget()
        self.pending_extra: dict | None = None
        self.finish = "stop"
        # Whether the stream ever reported WHY it ended. Every provider sends a
        # finish_reason on its final chunk, so the default above standing
        # untouched means the response stopped arriving rather than finishing:
        # the one signal that tells a truncated tool call apart from a malformed
        # one. Deliberately not keyed on the "[DONE]" sentinel, which is an
        # OpenAI convention some compatible backends never send, and which would
        # therefore relabel their genuinely malformed calls as dropped ones.
        self.saw_finish = False
        # The highest input and output counts reported so far, for providers whose
        # usage chunks are increments (see _raised_usage).
        self.usage_high = (0, 0)
        # Some local reasoning models (e.g. r1 via Ollama) emit their chain of
        # thought inline as <think>...</think> inside content rather than in a
        # separate reasoning field. Split it out so it is treated as thinking
        # (shown only when show_thinking) and never leaks into the reply or the
        # message history sent back next turn.
        self.think = _ThinkSplitter()


def _sse_payload(line: str, kind: str = "") -> str:
    """The payload of one SSE line, empty when it has none; bare JSON outside the framing is refused."""
    if not line.startswith("data:"):
        if line.lstrip().startswith(("{", "[")):
            _provider_object(line, kind)
            raise _ProviderResponseError()
        return ""
    return line[5:].strip()


def _usage_event(chunk: dict, *, total_counts_output: bool = False) -> dict | None:
    """The usage event of one chunk, or None when it reports no tokens.

    Gemini's compatibility layer leaves thinking tokens, which Google bills as output,
    out of completion_tokens and counts them only in total_tokens; with
    ``total_counts_output`` the remainder of the total is output.
    """
    # Usage must be read BEFORE the empty-choices skip: OpenAI's final
    # usage chunk (stream_options include_usage) carries choices: [].
    # Some backends (Gemini, Grok) volunteer usage on content chunks
    # instead; cumulative-replace semantics cover both. Ollama sends
    # usage only when include_usage is requested.
    usage = chunk.get("usage")
    if isinstance(usage, dict):
        pt = _usage_int(usage.get("prompt_tokens"))
        ct = _usage_int(usage.get("completion_tokens"))
        details = usage.get("prompt_tokens_details")
        cached = _usage_int(details.get("cached_tokens")) if isinstance(details, dict) else 0
        cached = cached or _usage_int(usage.get("prompt_cache_hit_tokens"))
        if total_counts_output:
            ct = max(ct, _usage_int(usage.get("total_tokens")) - pt)
        if pt or ct:
            return _norm(EV_USAGE, input_tokens=pt, output_tokens=ct, cache_read_tokens=cached)
    return None


def _raised_usage(usage: dict, stream: _ChatStream) -> dict | None:
    """The usage event when it raises the input or output count, else None.

    Workers AI reports the prompt on the first chunk, then each chunk's own output
    tokens, then the whole call's totals on the last chunk. A usage event replaces
    the call's count, so passing the increments on would make the count drop
    mid-call; the highest counts seen are the call's totals at every point.
    """
    high = (max(stream.usage_high[0], usage["input_tokens"]), max(stream.usage_high[1], usage["output_tokens"]))
    if high == stream.usage_high:
        return None
    stream.usage_high = high
    return {**usage, "input_tokens": high[0], "output_tokens": high[1]}


def _chunk_choice(chunk: dict, kind: str = "") -> tuple[dict, dict] | None:
    """The first choice of a chunk and its delta, None when it has no choices; refuses a bad shape or a block."""
    choices = chunk.get("choices")
    if choices is None and chunk.get("type") == "error":
        # A terminal error frame in the Responses shape, which Meta can send in a Chat Completions stream.
        _raise_stream_error(chunk, kind)
    if not isinstance(choices, list):
        raise _ProviderResponseError()
    if not choices:
        return None
    choice = choices[0]
    if not isinstance(choice, dict):
        raise _ProviderResponseError()
    delta = choice.get("delta") or {}
    if not isinstance(delta, dict):
        raise _ProviderResponseError()
    if delta.get("refusal") or choice.get("finish_reason") == "content_filter":
        raise _ProviderResponseError("provider_blocked", retryable=False)
    if delta.get("error"):
        # TokenHub documents its in-stream error inside the delta as well as at the top level.
        _raise_stream_error(delta["error"], kind)
    return choice, delta


def _segment_events(
    segments: list[tuple[str, str]], stream: _ChatStream, show_thinking: bool,
) -> Iterator[dict]:
    """Yield think-splitter segments: text joins the reply, thinking shows only when asked."""
    for kind, seg in segments:
        if kind == "text":
            stream.text_parts.append(seg)
            yield _norm(EV_TEXT, text=seg)
        elif show_thinking:
            yield _norm(EV_THINKING, text=seg)


def _mistral_block_events(content: list, stream: _ChatStream, show_thinking: bool) -> Iterator[dict]:
    """Retain Mistral's structured content blocks and yield what each one shows."""
    if not stream.mistral_content_parts and any(isinstance(block, dict) for block in content):
        # Replay sends only the retained parts, so text that streamed as plain deltas joins
        # them first. The think splitter is not fed after this, so its held tail ends here.
        yield from _segment_events(stream.think.flush(), stream, show_thinking)
        if stream.text_parts:
            stream.mistral_content_parts.append({"type": "text", "text": "".join(stream.text_parts)})
    for block in content:
        if not isinstance(block, dict):
            continue
        # Retain each structured block in its original order and
        # shape. Mistral explicitly requires the full assistant
        # content, including ThinkChunk, on subsequent turns.
        stream.mistral_content_parts.append(block)
        if block.get("type") == "thinking":
            thinking_text = "".join(
                str(item.get("text", ""))
                for item in block.get("thinking", [])
                if isinstance(item, dict) and item.get("type") == "text"
            )
            if thinking_text:
                if show_thinking:
                    yield _norm(EV_THINKING, text=thinking_text)
        elif block.get("type") == "text" and block.get("text"):
            seg = str(block["text"])
            stream.text_parts.append(seg)
            yield _norm(EV_TEXT, text=seg)


def _extend_mistral_text(stream: _ChatStream, content: str) -> None:
    """Add a plain string delta to the last text block, or open one after a structured block."""
    last = stream.mistral_content_parts[-1]
    if stream.mistral_text_runs and stream.mistral_text_runs[-1][0] is last:
        stream.mistral_text_runs[-1][1].append(content)
    elif last.get("type") == "text":
        stream.mistral_text_runs.append((last, [str(last.get("text", "")), content]))
    else:
        block = {"type": "text", "text": ""}
        stream.mistral_content_parts.append(block)
        stream.mistral_text_runs.append((block, [content]))


def _merge_tool_fragments(delta: dict, stream: _ChatStream) -> None:
    """Fold a delta's tool call fragments into `stream.calls`, refusing a bad shape."""
    # OpenAI-compatible servers serialize an unset field as null.
    fragments = delta.get("tool_calls")
    if fragments is None:
        fragments = []
    if not isinstance(fragments, list):
        raise _ProviderResponseError()
    if stream.gemini and isinstance(delta.get("extra_content"), dict):
        # A thought signature can arrive on the delta rather than the call.
        stream.pending_extra = delta["extra_content"]
    for tc in fragments:
        _merge_tool_fragment(tc, stream)


def _merge_tool_fragment(tc: Any, stream: _ChatStream) -> None:
    """Fold one tool call fragment into its slot; a rejected one is recorded before the refusal."""
    if not isinstance(tc, dict):
        raise _ProviderResponseError()
    idx = _gemini_tool_slot(stream.calls, tc) if stream.gemini else tc.get("index", 0)
    if type(idx) is not int or idx < 0:
        raise _ProviderResponseError()
    slot = stream.calls.setdefault(idx, {"id": None, "name": None, "args": _ArgumentText()})
    if tc.get("id"):
        slot["id"] = tc["id"]
    if stream.gemini:
        extra = tc.get("extra_content")
        if isinstance(extra, dict):
            slot["extra_content"] = extra
        elif stream.pending_extra is not None and "extra_content" not in slot:
            slot["extra_content"] = stream.pending_extra
        stream.pending_extra = None
    elif isinstance(tc.get("thought_signature"), str) and tc["thought_signature"]:
        # Infron carries a thought signature on the call itself.
        slot["thought_signature"] = tc["thought_signature"]
    fn = tc.get("function")
    if fn is None:
        fn = {}
    if not isinstance(fn, dict):
        raise _ProviderResponseError()
    if fn.get("name"):
        slot["name"] = fn["name"]
    if "arguments" in fn:
        if not isinstance(fn["arguments"], str):
            record_rejected_tool(slot["id"], slot["name"], fn["arguments"],
                                 reason="The provider must send tool arguments as JSON text.")
            raise _ProviderResponseError()
        if stream.gemini:
            slot["args"].merge_whole(fn["arguments"], stream.parse_budget)
        else:
            slot["args"].append(fn["arguments"])


# Finish reasons a provider documents under another name: xAI's end_turn and
# Together's eos end a reply naturally; Together and Fireworks list the legacy
# function_call beside tool_calls (with no call, _refuse_unusable_end refuses it).
_FINISH_ALIASES: dict[str, dict[str, str]] = {
    "grok": {"end_turn": "stop"},
    "together": {"eos": "stop", "function_call": "tool_calls"},
    "fireworks": {"function_call": "tool_calls"},
    "meta": {"function_call": "tool_calls"},
}


def _settle_finish(stream: _ChatStream) -> None:
    """Refuse a finish reason that means failure and normalize the rest."""
    if stream.finish in _FINISH_FAILURES:
        code, retryable = _FINISH_FAILURES[stream.finish]
        raise _ProviderResponseError(code, retryable=retryable)
    if stream.finish == "repetition_truncation":
        # MiMo cut a degenerate repetition short: the output stopped early.
        stream.finish = "length"
    stream.finish = _FINISH_ALIASES.get(stream.kind, {}).get(stream.finish, stream.finish)
    if stream.gemini and stream.finish == "stop" and stream.calls:
        # Gemini ends a tool-call response with "stop" rather than "tool_calls".
        stream.finish = "tool_calls"


def _checked_tool_calls(stream: _ChatStream) -> tuple[list[dict], list[dict], list[_CheckedCall], bool]:
    """Judge each accumulated call: (history form, runnable, checked rows, any unparseable JSON)."""
    assistant_tool_calls = []
    parsed_tools = []
    bad = False
    checked: list[_CheckedCall] = []
    for idx in sorted(stream.calls):
        slot = stream.calls[idx]
        received = slot["args"].text()
        args_str = received or "{}"
        hint = None
        try:
            parsed = json.loads(args_str)
            if not _valid_tool_call(slot["id"], slot["name"], parsed):
                record_rejected_tool(slot["id"], slot["name"], received,
                                     reason=_tool_call_problem(slot["id"], slot["name"]),
                                     finish_reason=stream.finish if stream.saw_finish else None)
                raise _ProviderResponseError(retryable=stream.finish != "length")
        except json.JSONDecodeError as exc:
            bad = True
            parsed = None
            hint = _json_error_hint(args_str, exc)
            reason = ("The output length limit interrupted the tool arguments." if stream.finish == "length"
                      else "The stream ended before the tool arguments were complete." if not stream.saw_finish
                      else "Tool arguments are not valid JSON.")
            record_rejected_tool(slot["id"], slot["name"], received, reason=reason,
                                 finish_reason=stream.finish if stream.saw_finish else None, error=exc)
        checked.append((slot["id"], slot["name"], parsed, hint))
        assistant_tool_calls.append({
            "id": slot["id"], "type": "function",
            "function": {"name": slot["name"], "arguments": args_str},
            # Gemini's thought signature must return with its call, unchanged,
            # or the next request is refused.
            **({"extra_content": slot["extra_content"]} if slot.get("extra_content") else {}),
            **({"thought_signature": slot["thought_signature"]} if slot.get("thought_signature") else {}),
        })
        if parsed is not None:
            parsed_tools.append({"id": slot["id"], "name": slot["name"], "input": parsed})
    return assistant_tool_calls, parsed_tools, checked, bad


def _bad_tool_call_event(
    stream: _ChatStream, assistant_msg: dict, assistant_tool_calls: list[dict], checked: list[_CheckedCall],
) -> dict:
    """The one event that ends a response whose tool arguments never parse as JSON."""
    # The model emitted a tool call whose arguments never parse as JSON.
    # Do not dispatch garbage; end the turn with a clear error rather
    # than hanging. THREE causes, and each sends the operator somewhere
    # different, so each gets its own code (the panel localizes on the
    # code, not the message, so one code cannot carry three sentences).
    #
    # A stream that stopped on the output-token limit was TRUNCATED (for
    # example a whole-dashboard write exceeding the provider's default
    # cap), so the fix is a smaller change. A stream that never reported
    # a finish_reason did not finish: the connection dropped mid-call,
    # the fix is to send it again, and NOTHING about what the model wrote
    # was wrong. Reporting that as malformed output would send the
    # operator to inspect a config that was fine. Anything else genuinely
    # is malformed output (a known Ollama failure mode).
    if stream.finish == "length":
        code = "tool_call_truncated"
        retryable = False
        message = (
            "The model hit its output length limit in the middle of a tool "
            "call, so the action was not run. The requested change was too "
            "large to emit in one call; try asking for a smaller change."
        )
    elif not stream.saw_finish:
        code = "tool_call_cut"
        retryable = True
        message = (
            "The connection to the model ended in the middle of a tool "
            "call, so the action was not run. Nothing was applied and the "
            "request itself was not at fault; send it again."
        )
    else:
        # A finished tool-call response whose JSON is the model's own
        # syntax error. Hand it back with the position and likely missing
        # closer so the model can resend it. Replayed history carries `{}`
        # for the unparseable arguments: several OpenAI-compatible servers
        # parse historical arguments and would refuse every later request.
        event = _invalid_tool_calls(checked, {
            **assistant_msg,
            "tool_calls": [
                call if hint is None else {**call, "function": {**call["function"], "arguments": "{}"}}
                for call, (_id, _name, _parsed, hint) in zip(assistant_tool_calls, checked)
            ],
        }) if stream.finish == "tool_calls" else None
        if event is not None:
            return event
        return _invalid_tools_error()
    return _norm(EV_ERROR, status=0, code=code,
                 message=message, retryable=retryable, diagnostic={'category': code})


def _refuse_unusable_end(stream: _ChatStream, parsed_tools: list[dict]) -> None:
    """Refuse a stream that never finished, ended oddly, or whose calls cannot run."""
    if not stream.saw_finish:
        for slot in stream.calls.values():
            record_rejected_tool(slot["id"], slot["name"], slot["args"].text(),
                                 reason="The provider response ended before the tool call was complete.")
        raise _ProviderResponseError("provider_incomplete")
    if stream.finish not in ("stop", "tool_calls", "length"):
        raise _ProviderResponseError()
    if stream.finish == "tool_calls" and not parsed_tools:
        raise _ProviderResponseError()
    if parsed_tools and stream.finish != "tool_calls":
        raise _ProviderResponseError("provider_incomplete", retryable=stream.finish != "length")
    if len({tool["id"] for tool in parsed_tools}) != len(parsed_tools):
        for tool in parsed_tools:
            record_rejected_tool(tool["id"], tool["name"], tool["input"],
                                 reason="The response contains duplicate tool call IDs.",
                                 finish_reason=stream.finish)
        raise _ProviderResponseError()


def _estimated_prompt_tokens(body: dict) -> int:
    """A token estimate for the messages and tools of one request, calibrated on a local Ollama."""
    size = len(json.dumps(body.get("messages") or [], ensure_ascii=False))
    size += len(json.dumps(body.get("tools") or [], ensure_ascii=False))
    return int(size / AGENT_CHAT_PROMPT_CHARS_PER_TOKEN)


def _ollama_context_problem(prompt_tokens: int, context: int | None) -> dict | None:
    """The refusal for a prompt longer than the loaded Ollama context, or None."""
    # The reply shares the context: a prompt filling it would push its own start out as the reply grows.
    if context is None or prompt_tokens <= context * (1 - AGENT_CHAT_OLLAMA_REPLY_SHARE):
        return None
    suggested = 1 << max(prompt_tokens * 5 // 4, 1).bit_length()
    params = {"needed": prompt_tokens, "context": context, "suggested": suggested}
    return _norm(EV_ERROR, status=0, code="ollama_context_too_small", retryable=False, message_params=params,
                 message=(f"Phoenix's prompt is about {prompt_tokens} tokens, but the Ollama server loaded this "
                          f"model with a context of {context} tokens, so it would silently drop the start of the "
                          f"prompt. Set OLLAMA_CONTEXT_LENGTH (or the model's num_ctx) to at least {suggested}."))
