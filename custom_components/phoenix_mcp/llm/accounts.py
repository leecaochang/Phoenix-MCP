"""Provider definitions, stored accounts and their secrets."""

from __future__ import annotations

import asyncio
from collections import Counter
import dataclasses
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import json
import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse, urlunparse
import uuid

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util.dt import utcnow

from ..durable_storage import DurableStorageError, DurableStore
from ..model_selection import effective_model
from ..provider_constants import (
    AGENT_CHAT_CEREBRAS_BASE_URL, AGENT_CHAT_CLAUDE_BASE_URL, AGENT_CHAT_CLOUDFLARE_BASE_URL, AGENT_CHAT_DEEPSEEK_BASE_URL,
    AGENT_CHAT_FIREWORKS_BASE_URL, AGENT_CHAT_GEMINI_BASE_URL, AGENT_CHAT_GROK_BASE_URL,
    AGENT_CHAT_GROK_US_BASE_URL, AGENT_CHAT_GROQ_BASE_URL, AGENT_CHAT_INFRON_BALANCE_URL, AGENT_CHAT_LOCAL_SERVER_KINDS, AGENT_CHAT_LOCAL_SERVER_NAMES,
    AGENT_CHAT_AZURE_HOST_SUFFIXES, AGENT_CHAT_BEDROCK_BASE_URL, AGENT_CHAT_BEDROCK_CONTROL_URL,
    AGENT_CHAT_BEDROCK_MODELS_PATH, AGENT_CHAT_BEDROCK_REGIONS, AGENT_CHAT_INFRON_BASE_URL, AGENT_CHAT_KIMI_BASE_URL,
    AGENT_CHAT_KIMI_CHINA_BASE_URL, AGENT_CHAT_LEARNABLE_OPTIONS, AGENT_CHAT_LEARNED_REFUSAL_TTL_DAYS, REFUSED_LEVEL_PREFIX,
    AGENT_CHAT_MAX_CATALOG_MODELS, AGENT_CHAT_MAX_MODEL_ID_LENGTH,
    AGENT_CHAT_MAX_TOOLS_PER_REQUEST, AGENT_CHAT_META_BASE_URL, AGENT_CHAT_MIMO_BASE_URL,
    AGENT_CHAT_MIMO_TOKEN_PLAN_AMS_BASE_URL, AGENT_CHAT_MIMO_TOKEN_PLAN_BASE_URL,
    AGENT_CHAT_MIMO_TOKEN_PLAN_SGP_BASE_URL, AGENT_CHAT_MINIMAX_BASE_URL,
    AGENT_CHAT_MINIMAX_CHINA_BASE_URL, AGENT_CHAT_MINIMAX_US_BASE_URL, AGENT_CHAT_MISTRAL_BASE_URL, AGENT_CHAT_MISTRAL_EU_BASE_URL,
    AGENT_CHAT_MISTRAL_US_BASE_URL, AGENT_CHAT_NVIDIA_BASE_URL, AGENT_CHAT_OLLAMA_CLOUD_BASE_URL,
    AGENT_CHAT_OPENAI_BASE_URL, AGENT_CHAT_OPENAI_EU_BASE_URL, AGENT_CHAT_OPENAI_REGION_PREFIXES,
    AGENT_CHAT_OPENAI_US_BASE_URL, AGENT_CHAT_OPENCODE_BASE_URL, AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    AGENT_CHAT_OPENCODE_CONSOLE_MODELS_URL, AGENT_CHAT_OPENROUTER_BASE_URL, AGENT_CHAT_OPENROUTER_EU_BASE_URL,
    AGENT_CHAT_OPENROUTER_US_BASE_URL,
    AGENT_CHAT_SECRETS_STORAGE_KEY, AGENT_CHAT_SECRETS_STORAGE_VERSION,
    AGENT_CHAT_TENCENT_GUANGZHOU_BASE_URL, AGENT_CHAT_TENCENT_SINGAPORE_BASE_URL,
    AGENT_CHAT_TENCENT_US_BASE_URL, AGENT_CHAT_TOGETHER_BASE_URL, AGENT_CHAT_TOOL_LOADING_DEFAULT,
    AGENT_CHAT_TOOL_LOADING_MODES, AGENT_CHAT_ZAI_BASE_URL,
    AGENT_CHAT_ZAI_CHINA_BASE_URL, AGENT_CHAT_ZAI_CODING_BASE_URL,
)
from ..routing.routing_tables import (
    DECISION_CLOUDFLARE_BASE_URL, DECISION_GEMINI_BASE_URL, DECISION_OPENAI_BASE_URL, DECISION_OPENCODE_BASE_URL,
    DECISION_TYPESAFE_BASE_URL, DECISION_TYPESAFE_MODEL, DECISION_PERPLEXITY_BASE_URL, DECISION_LIQUID_BASE_URL,
    DECISION_NVIDIA_BASE_URL, DECISION_OPENROUTER_BASE_URL,
    DECISION_LOCAL_PROBE_CHOICES, DECISION_MIN_CHOICE_PROBABILITY,
)
from ..routing.decision_types import bounded_threshold, model_threshold
from ..time_text import parse_datetime

_LOGGER = logging.getLogger(__name__)

# How many distinct model ids an account remembers having seen listed.
_MODEL_SEEN_LIMIT = 1000


# What a probe finds and a provider's catalogue may not state, and the successor a provider named,
# which must outlive the model's own row once the catalogue drops it.
# Probed facts a catalogue read does not retest, so they outlive it. A local model's thinking switch is
# found only by Check Options, as its server declares nothing about it. A probed image result is left
# out on purpose: an answered miss records False, and a refresh is how it gets checked again.
_PROBED_CAPABILITIES = ("effort_levels", "temperature", "replacement", "thinking", "effort", "thinking_off",
                        "choice_limit", "keep_alive")


# Bounds on a stored capability row's own keys and text values; model ids use the catalogue's.
_CAPABILITY_KEY_LENGTH = 64
_CAPABILITY_LIST_ITEMS = 32


def _stored_text(value: Any, limit: int) -> bool:
    """Whether provider text may be stored: printable and within `limit`.

    isprintable also refuses a lone surrogate, which would fail every later Store save.
    """
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _stored_value(value: Any) -> Any:
    """A capability value fit to store, or None when it is not.

    An empty string is kept: `thinking_off: ""` says the model cannot stop thinking.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value if abs(value) <= 9_007_199_254_740_991 else None
    if isinstance(value, str):
        return value if value == "" or _stored_text(value, AGENT_CHAT_MAX_MODEL_ID_LENGTH) else None
    if isinstance(value, list) and len(value) <= _CAPABILITY_LIST_ITEMS:
        kept = [item for item in value if _stored_text(item, AGENT_CHAT_MAX_MODEL_ID_LENGTH)]
        return kept if len(kept) == len(value) else None
    return None


def _stored_capabilities(capabilities: Any) -> dict[str, dict]:
    """Provider-declared capabilities within the bounds every stored provider string keeps.

    A row under an id that could not be a catalogue model, and any key or value out of bounds, is
    dropped rather than stored.
    """
    out: dict[str, dict] = {}
    for model, row in (capabilities if isinstance(capabilities, dict) else {}).items():
        if len(out) >= AGENT_CHAT_MAX_CATALOG_MODELS:
            break
        if not _stored_text(model, AGENT_CHAT_MAX_MODEL_ID_LENGTH) or not isinstance(row, dict):
            continue
        kept: dict[str, Any] = {}
        for key, value in row.items():
            stored = _stored_value(value) if _stored_text(key, _CAPABILITY_KEY_LENGTH) else None
            if stored is not None:
                kept[key] = stored
        out[model] = kept
    return out


def _with_probed(capabilities: dict, previous: Any) -> dict:
    """The new capabilities, plus each probed fact of `previous` they do not mention."""
    merged = {model: dict(row) for model, row in capabilities.items()}
    for model, row in (previous if isinstance(previous, dict) else {}).items():
        kept = {key: row[key] for key in _PROBED_CAPABILITIES
                if isinstance(row, dict) and key in row and key not in merged.get(model, {})}
        if kept:
            merged[model] = {**merged.get(model, {}), **kept}
    return merged


def _catalog_of(cfg: dict) -> dict:
    """The cached provider catalogue of a stored account, or {} when it has none."""
    catalog = cfg.get("catalog")
    return catalog if isinstance(catalog, dict) else {}


# --------------------------------------------------------------------------- #
# Secrets / provider configuration store
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ProviderConfig:
    """Resolved config for one provider request (secret + non-secret combined)."""

    kind: str
    model: str
    base_url: str
    api_key: str | None = None
    # Tri-state: True is explicit provider/model evidence, False is explicit
    # refusal, and None means unknown. Unknown must remain text-only.
    vision: bool | None = None
    endpoint_id: str | None = None
    decision_routing_revision: str = ""
    # How the model turns thinking off, as the provider declared it: a request
    # value such as "disabled", "" when it cannot, None when nothing was declared.
    thinking_off: str | None = None
    # False when the provider declared that the model takes no effort level.
    effort: bool | None = None
    # The account's tool-loading setting: auto, always or never (provider_constants).
    tool_loading: str = "auto"
    # The probability a decision account's answer must reach to act; conversation accounts ignore it.
    decision_threshold: float = DECISION_MIN_CHOICE_PROBABILITY
    # The most choices one question may carry, as a local decision server was found to accept;
    # None when not learned, and then the server's model list or the fallback format decides.
    decision_choice_limit: int | None = None
    # True when a local decision server was found to be Ollama, which keeps a model loaded
    # as long as a request asks.
    decision_keep_alive: bool = False
    # True when the server reported this model as running elsewhere (an Ollama cloud model
    # listed under a plain name), so it never counts as running in the home.
    remote: bool = False
    # The model an Azure deployment runs, as the resource listed it; the deployment's name is free text.
    deployment_model: str | None = None


@dataclass(frozen=True)
class ProviderChoice:
    """One safe, non-secret choice rendered by a provider setup field."""

    value: str
    label: str
    label_key: str | None = None
    base_url: str | None = None
    models_url: str | None = None
    # A caveat the form shows while this choice is selected, such as plan terms.
    note_key: str | None = None

    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {"value": self.value, "label": self.label}
        if self.label_key:
            out["label_key"] = self.label_key
        if self.note_key:
            out["note_key"] = self.note_key
        return out


@dataclass(frozen=True)
class ProviderField:
    """One declarative credential/setup field for the shared panel form."""

    id: str
    type: str
    label_key: str
    required: bool = True
    placeholder: str | None = None
    choices: tuple[ProviderChoice, ...] = ()

    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id, "type": self.type, "label_key": self.label_key,
            "required": self.required,
        }
        if self.placeholder:
            out["placeholder"] = self.placeholder
        if self.choices:
            out["choices"] = [choice.public() for choice in self.choices]
        return out


@dataclass(frozen=True)
class ProviderDefinition:
    """Immutable provider registration, including protocol and setup policy."""

    kind: str
    label: str
    adapter: str
    base_url: str
    model: str = ""
    label_key: str | None = None
    fields: tuple[ProviderField, ...] = ()
    endpoints: tuple[ProviderChoice, ...] = ()
    include_usage: bool = False
    reasoning: str = "effort"
    model_filter: str = "chat"
    models_shape: str = "data"
    validation_error: str | None = None
    ollama: str | None = None
    purpose: str = "conversation"
    # Most tools one request may carry; a larger catalog is refused before the
    # call rather than answered by the provider's HTTP 400. None: no known cap.
    max_tools: int | None = None
    # How tool calls arrive in a stream. "openai" concatenates argument deltas
    # by index; "gemini" is Gemini's compatibility layer (see _ArgumentText.merge_whole).
    tool_stream: str = "openai"
    # What proves an API key, for a provider whose model list answers without one.
    key_check_url: str | None = None
    # The JSON mode the provider documents for a reply without tools: "schema" takes a JSON schema
    # (Anthropic's output_config, the Responses text format, chat completions' json_schema), "object"
    # only promises a JSON object (json_object). None: the request carries no format.
    json_mode: str | None = None

    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": self.kind, "label": self.label,
            "fields": [field.public() for field in self.fields],
        }
        if self.label_key:
            out["label_key"] = self.label_key
        return out


_API_KEY_FIELD = ProviderField(
    "api_key", "secret", "settings.agentcliApiKey",
)
# Cloudflare addresses carry the account id; Phoenix builds the address from it.
_CLOUDFLARE_ACCOUNT_FIELD = ProviderField(
    "account_id", "text", "settings.agentcliAccountId", placeholder="0123456789abcdef0123456789abcdef",
)
_OLLAMA_URL_FIELD = ProviderField(
    "base_url", "url", "settings.agentcliServerUrl", placeholder="http://host:11434",
)
# llama.cpp, vLLM, Bionic and LocalAI serve the OpenAI paths under /v1; a key is optional.
_LOCAL_OPENAI_URL_FIELD = ProviderField(
    "base_url", "url", "settings.agentcliServerUrl", placeholder="http://host:8080/v1",
)
_OPTIONAL_API_KEY_FIELD = ProviderField(
    "api_key", "secret", "settings.agentcliApiKeyOptional", required=False,
)
# Ollama, llama.cpp and laya-serve answer System One decisions under /v1.
_LOCAL_DECISION_URL_FIELD = ProviderField(
    "base_url", "url", "settings.agentcliServerUrl", placeholder="http://host:11434/v1",
)
# Any address of the resource will do; Phoenix keeps its host (see AGENT_CHAT_AZURE_HOST_SUFFIXES).
_AZURE_URL_FIELD = ProviderField(
    "base_url", "url", "settings.agentcliAzureEndpoint",
    placeholder="https://{resource}.services.ai.azure.com",
)
_QWEN_URL_FIELD = ProviderField(
    "base_url", "url", "settings.agentcliBaseUrl",
    placeholder="https://{WorkspaceId}.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
)
_ZAI_ENDPOINTS = (
    ProviderChoice(
        "standard", "Standard API", "settings.agentcliZaiStandard",
        AGENT_CHAT_ZAI_BASE_URL,
    ),
    # Z.ai allows the Coding Plan only in its supported tools.
    ProviderChoice(
        "coding", "Coding Plan", "settings.agentcliZaiCoding",
        AGENT_CHAT_ZAI_CODING_BASE_URL, note_key="settings.agentcliZaiCodingTerms",
    ),
    ProviderChoice(
        "china", "China (BigModel)", "settings.agentcliZaiChina",
        AGENT_CHAT_ZAI_CHINA_BASE_URL,
    ),
)
_ZAI_ENDPOINT_FIELD = ProviderField(
    "endpoint_id", "choice", "settings.agentcliZaiPlan",
    choices=_ZAI_ENDPOINTS,
)

_TENCENT_ENDPOINTS = (
    ProviderChoice("singapore", "Singapore", "settings.agentcliSingapore", AGENT_CHAT_TENCENT_SINGAPORE_BASE_URL),
    ProviderChoice("guangzhou", "Guangzhou", "settings.agentcliGuangzhou", AGENT_CHAT_TENCENT_GUANGZHOU_BASE_URL),
    ProviderChoice("silicon_valley", "Silicon Valley", "settings.agentcliSiliconValley", AGENT_CHAT_TENCENT_US_BASE_URL),
)
_TENCENT_ENDPOINT_FIELD = ProviderField(
    "endpoint_id", "choice", "settings.agentcliSite", choices=_TENCENT_ENDPOINTS,
)

def _region_field(choices: tuple[ProviderChoice, ...]) -> ProviderField:
    return ProviderField("endpoint_id", "choice", "settings.agentcliRegion", choices=choices)


_GLOBAL = ("global", "Global", "settings.agentcliRegionGlobal")
# A Region is named by its code, which is the same in every language.
_BEDROCK_ENDPOINTS = tuple(
    ProviderChoice(
        region, region, None, AGENT_CHAT_BEDROCK_BASE_URL.format(region=region),
        AGENT_CHAT_BEDROCK_CONTROL_URL.format(region=region) + AGENT_CHAT_BEDROCK_MODELS_PATH,
    )
    for region in AGENT_CHAT_BEDROCK_REGIONS
)
_KIMI_ENDPOINTS = (
    ProviderChoice(*_GLOBAL, AGENT_CHAT_KIMI_BASE_URL),
    ProviderChoice("china", "China", "settings.agentcliRegionChina", AGENT_CHAT_KIMI_CHINA_BASE_URL),
)
_MISTRAL_ENDPOINTS = (
    ProviderChoice(*_GLOBAL, AGENT_CHAT_MISTRAL_BASE_URL),
    ProviderChoice("eu", "Europe", "settings.agentcliRegionEu", AGENT_CHAT_MISTRAL_EU_BASE_URL),
    ProviderChoice("us", "United States", "settings.agentcliRegionUs", AGENT_CHAT_MISTRAL_US_BASE_URL),
)
_OPENAI_REGION_NAMES = {
    "ae": ("United Arab Emirates", "settings.agentcliRegionAe"), "au": ("Australia", "settings.agentcliRegionAu"),
    "ca": ("Canada", "settings.agentcliRegionCa"), "jp": ("Japan", "settings.agentcliRegionJp"),
    "in": ("India", "settings.agentcliRegionIn"), "sg": ("Singapore", "settings.agentcliSingapore"),
    "kr": ("South Korea", "settings.agentcliRegionKr"), "gb": ("United Kingdom", "settings.agentcliRegionGb"),
}
_OPENAI_ENDPOINTS = (
    ProviderChoice(*_GLOBAL, AGENT_CHAT_OPENAI_BASE_URL),
    ProviderChoice("us", "United States", "settings.agentcliRegionUs", AGENT_CHAT_OPENAI_US_BASE_URL),
    ProviderChoice("eu", "Europe", "settings.agentcliRegionEu", AGENT_CHAT_OPENAI_EU_BASE_URL),
    *(ProviderChoice(prefix, *_OPENAI_REGION_NAMES[prefix], f"https://{prefix}.api.openai.com/v1")
      for prefix in AGENT_CHAT_OPENAI_REGION_PREFIXES),
)
_MINIMAX_ENDPOINTS = (
    ProviderChoice(*_GLOBAL, AGENT_CHAT_MINIMAX_BASE_URL),
    ProviderChoice("china", "China", "settings.agentcliRegionChina", AGENT_CHAT_MINIMAX_CHINA_BASE_URL),
    ProviderChoice("us", "United States", "settings.agentcliRegionUs", AGENT_CHAT_MINIMAX_US_BASE_URL),
)
_OPENROUTER_ENDPOINTS = (
    ProviderChoice(*_GLOBAL, AGENT_CHAT_OPENROUTER_BASE_URL),
    ProviderChoice("eu", "Europe", "settings.agentcliRegionEu", AGENT_CHAT_OPENROUTER_EU_BASE_URL),
    ProviderChoice("us", "United States", "settings.agentcliRegionUs", AGENT_CHAT_OPENROUTER_US_BASE_URL),
)
_GROK_ENDPOINTS = (
    ProviderChoice(*_GLOBAL, AGENT_CHAT_GROK_BASE_URL),
    ProviderChoice("us", "United States", "settings.agentcliRegionUs", AGENT_CHAT_GROK_US_BASE_URL),
)
_MIMO_ENDPOINTS = (
    ProviderChoice("payg", "Pay as You Go", "settings.agentcliMimoPayg", AGENT_CHAT_MIMO_BASE_URL),
    # A Token Plan key works only on the host its subscription page names, and its
    # terms forbid use from application backends.
    ProviderChoice("token_plan", "Token Plan (China)", "settings.agentcliMimoTokenPlan", AGENT_CHAT_MIMO_TOKEN_PLAN_BASE_URL,
                   note_key="settings.agentcliMimoTokenPlanTerms"),
    ProviderChoice("token_plan_sgp", "Token Plan (Singapore)", "settings.agentcliMimoTokenPlanSingapore",
                   AGENT_CHAT_MIMO_TOKEN_PLAN_SGP_BASE_URL, note_key="settings.agentcliMimoTokenPlanTerms"),
    ProviderChoice("token_plan_ams", "Token Plan (Europe)", "settings.agentcliMimoTokenPlanEurope",
                   AGENT_CHAT_MIMO_TOKEN_PLAN_AMS_BASE_URL, note_key="settings.agentcliMimoTokenPlanTerms"),
)
# Console first for new accounts: OpenCode no longer documents Zen.
_OPENCODE_ENDPOINTS = (
    ProviderChoice(
        "console", "Console", "settings.agentcliOpenCodeConsole",
        AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL, AGENT_CHAT_OPENCODE_CONSOLE_MODELS_URL,
    ),
    ProviderChoice("zen", "Zen (legacy)", "settings.agentcliOpenCodeZen", AGENT_CHAT_OPENCODE_BASE_URL),
)
# The route a stored account without an endpoint_id was saved on, where that is not the first
# choice: OpenCode accounts from before Console routing are Zen accounts.
_STORED_DEFAULT_ENDPOINT = {"opencode": "zen"}

_PROVIDER_LABEL_KEYS = {
    "claude": "settings.providerAnthropic",
    "azure": "settings.providerAzure",
    "bedrock": "settings.providerBedrock",
    "deepseek": "settings.providerDeepSeek",
    "chatgpt": "settings.providerOpenAI",
    "gemini": "settings.providerGemini",
    "grok": "settings.providerGrok",
    "groq": "settings.providerGroq",
    "infron": "settings.providerInfron",
    "kimi": "settings.providerKimi",
    "meta": "settings.providerMeta",
    "minimax": "settings.providerMiniMax",
    "mistral": "settings.providerMistral",
    "mimo": "settings.providerMiMo",
    "tencent": "settings.providerTencent",
    "nvidia": "settings.providerNvidia",
    "opencode": "settings.providerOpenCodeZen",
    "ollama_cloud": "settings.providerOllamaCloud",
    "ollama": "settings.providerOllamaLocal",
    "local_openai": "settings.providerLocalOpenAI",
    "openrouter": "settings.providerOpenRouter",
    "together": "settings.providerTogether",
    "cerebras": "settings.providerCerebras",
    "cloudflare": "settings.providerCloudflare",
    "fireworks": "settings.providerFireworks",
    "qwen": "settings.providerQwen",
    "zai": "settings.providerZai",
}


def _definition(
    kind: str, label: str, base_url: str, *, adapter: str = "openai",
    model: str = "", label_key: str | None = None,
    fields: tuple[ProviderField, ...] = (_API_KEY_FIELD,),
    endpoints: tuple[ProviderChoice, ...] = (), include_usage: bool = False,
    reasoning: str = "effort", model_filter: str = "chat",
    models_shape: str = "data", validation_error: str | None = None,
    ollama: str | None = None, max_tools: int | None = None, tool_stream: str = "openai",
    key_check_url: str | None = None, json_mode: str | None = None,
) -> ProviderDefinition:
    return ProviderDefinition(
        kind, label, adapter, base_url, model,
        label_key or _PROVIDER_LABEL_KEYS[kind], fields, endpoints,
        include_usage, reasoning, model_filter, models_shape, validation_error,
        ollama, max_tools=max_tools, tool_stream=tool_stream, key_check_url=key_check_url, json_mode=json_mode,
    )


PROVIDER_DEFINITIONS: dict[str, ProviderDefinition] = {
    item.kind: item for item in (
        _definition("claude", "Anthropic", AGENT_CHAT_CLAUDE_BASE_URL, adapter="anthropic", json_mode="schema"),
        _definition("deepseek", "DeepSeek", AGENT_CHAT_DEEPSEEK_BASE_URL, include_usage=True, reasoning="deepseek",
                    json_mode="object"),
        _definition(
            "chatgpt", "OpenAI", AGENT_CHAT_OPENAI_BASE_URL, adapter="openai_responses", include_usage=True,
            model_filter="openai", json_mode="schema",
            # No tool cap: OpenAI documents none for the Responses API.
            fields=(_region_field(_OPENAI_ENDPOINTS), _API_KEY_FIELD), endpoints=_OPENAI_ENDPOINTS,
        ),
        # Gemini's compatibility layer reports streaming usage only when asked, as OpenAI's does.
        _definition("gemini", "Gemini", AGENT_CHAT_GEMINI_BASE_URL, include_usage=True, reasoning="gemini",
                    model_filter="gemini", tool_stream="gemini", max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST,
                    json_mode="schema"),
        _definition(
            "grok", "Grok", AGENT_CHAT_GROK_BASE_URL, include_usage=True,
            fields=(_region_field(_GROK_ENDPOINTS), _API_KEY_FIELD), endpoints=_GROK_ENDPOINTS, json_mode="schema",
        ),
        _definition("groq", "Groq", AGENT_CHAT_GROQ_BASE_URL, include_usage=True,
                    max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST),
        _definition(
            "kimi", "Kimi", AGENT_CHAT_KIMI_BASE_URL, include_usage=True, reasoning="kimi",
            fields=(_region_field(_KIMI_ENDPOINTS), _API_KEY_FIELD), endpoints=_KIMI_ENDPOINTS,
            max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST,
        ),
        _definition("meta", "Meta", AGENT_CHAT_META_BASE_URL, include_usage=True, reasoning="meta", model_filter="meta"),
        _definition("minimax", "MiniMax", AGENT_CHAT_MINIMAX_BASE_URL, adapter="anthropic",
                    fields=(_region_field(_MINIMAX_ENDPOINTS), _API_KEY_FIELD), endpoints=_MINIMAX_ENDPOINTS),
        _definition(
            "mistral", "Mistral AI", AGENT_CHAT_MISTRAL_BASE_URL, reasoning="mistral", model_filter="mistral",
            fields=(_region_field(_MISTRAL_ENDPOINTS), _API_KEY_FIELD), endpoints=_MISTRAL_ENDPOINTS,
            max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST, json_mode="schema",
        ),
        _definition("nvidia", "NVIDIA NIM", AGENT_CHAT_NVIDIA_BASE_URL, reasoning="probed_effort", model_filter="nvidia"),
        _definition(
            "mimo", "Xiaomi MiMo", AGENT_CHAT_MIMO_BASE_URL, reasoning="mimo", model_filter="mimo",
            fields=(_region_field(_MIMO_ENDPOINTS), _API_KEY_FIELD), endpoints=_MIMO_ENDPOINTS,
        ),
        _definition(
            "tencent", "Tencent Cloud TokenHub", AGENT_CHAT_TENCENT_SINGAPORE_BASE_URL,
            fields=(_TENCENT_ENDPOINT_FIELD, _API_KEY_FIELD), endpoints=_TENCENT_ENDPOINTS, include_usage=True,
            reasoning="probed_effort", model_filter="tencent",
        ),
        _definition(
            "opencode", "OpenCode", AGENT_CHAT_OPENCODE_BASE_URL,
            fields=(ProviderField("endpoint_id", "choice", "settings.agentcliOpenCodeRoute",
                                  choices=_OPENCODE_ENDPOINTS), _API_KEY_FIELD),
            endpoints=_OPENCODE_ENDPOINTS, reasoning="probed_effort", model_filter="opencode",
        ),
        _definition("ollama_cloud", "Ollama (cloud)", AGENT_CHAT_OLLAMA_CLOUD_BASE_URL, include_usage=True, reasoning="ollama",
                    ollama="cloud", json_mode="schema"),
        _definition("ollama", "Ollama (local)", "", fields=(_OLLAMA_URL_FIELD,), include_usage=True, reasoning="ollama",
                    ollama="local", json_mode="schema"),
        # A server the operator runs. It declares no capabilities, so tools, images and
        # reasoning levels are learned from probes and refusals; the OpenAI cap is kept. No JSON mode:
        # llama.cpp held to a schema lets a thinking model reason until its token limit and answer
        # nothing (measured with Qwen3.5-9B), while Ollama's own server answers in shape.
        _definition("local_openai", "OpenAI-Compatible", "",
                    fields=(_LOCAL_OPENAI_URL_FIELD, _OPTIONAL_API_KEY_FIELD), include_usage=True,
                    reasoning="probed_effort", model_filter="local", max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST),
        # OpenRouter forwards the tools array to the routed provider, and OpenAI's
        # models behind it refuse more than 128.
        _definition("openrouter", "OpenRouter", AGENT_CHAT_OPENROUTER_BASE_URL, include_usage=True, reasoning="probed_effort",
                    model_filter="openrouter", max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST, json_mode="schema",
                    fields=(_region_field(_OPENROUTER_ENDPOINTS), _API_KEY_FIELD), endpoints=_OPENROUTER_ENDPOINTS),
        # Infron forwards the tools array the same way, to the same vendors.
        _definition("infron", "Infron", AGENT_CHAT_INFRON_BASE_URL, include_usage=True, reasoning="probed_effort",
                    model_filter="infron", max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST,
                    key_check_url=AGENT_CHAT_INFRON_BALANCE_URL),
        _definition(
            "together", "Together", AGENT_CHAT_TOGETHER_BASE_URL,
            model_filter="together", models_shape="list",
        ),
        _definition("cerebras", "Cerebras", AGENT_CHAT_CEREBRAS_BASE_URL),
        # Azure serves OpenAI's models too, so the OpenAI tool cap is kept. It checks reasoning_effort
        # per deployment, refusing a level the model lacks, so the levels are probed.
        _definition("azure", "Microsoft Azure", "", fields=(_AZURE_URL_FIELD, _API_KEY_FIELD), include_usage=True,
                    reasoning="probed_effort", model_filter="azure", models_shape="azure",
                    max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST),
        # Bedrock hosts OpenAI's models too, so the OpenAI tool cap is kept. It lists what each model
        # supports and refuses a reasoning level a model lacks, so the levels are probed.
        _definition("bedrock", "Amazon Bedrock", AGENT_CHAT_BEDROCK_BASE_URL.format(region=AGENT_CHAT_BEDROCK_REGIONS[0]),
                    fields=(_region_field(_BEDROCK_ENDPOINTS), _API_KEY_FIELD), endpoints=_BEDROCK_ENDPOINTS,
                    include_usage=True, reasoning="probed_effort", model_filter="bedrock", models_shape="bedrock",
                    max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST),
        # Workers AI accepts stream_options and reasoning_effort; it documents no cap on tools,
        # so the OpenAI limit is kept as a precaution.
        _definition("cloudflare", "Cloudflare Workers AI", AGENT_CHAT_CLOUDFLARE_BASE_URL,
                    fields=(_CLOUDFLARE_ACCOUNT_FIELD, _API_KEY_FIELD), include_usage=True,
                    reasoning="probed_effort", model_filter="cloudflare", models_shape="cloudflare",
                    max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST),
        _definition(
            "fireworks", "Fireworks", AGENT_CHAT_FIREWORKS_BASE_URL,
            validation_error="fireworks",
        ),
        _definition(
            "qwen", "Alibaba Cloud Model Studio / Qwen", "",
            fields=(_API_KEY_FIELD, _QWEN_URL_FIELD), include_usage=True,
            reasoning="qwen", validation_error="qwen_openai",
        ),
        _definition("zai", "Z.ai", AGENT_CHAT_ZAI_BASE_URL, fields=(_ZAI_ENDPOINT_FIELD, _API_KEY_FIELD), endpoints=_ZAI_ENDPOINTS, reasoning="zai",
                    max_tools=AGENT_CHAT_MAX_TOOLS_PER_REQUEST),
    )
}

# Decision accounts share credential storage but cannot enter conversational loops.
PROVIDER_DEFINITIONS["typesafe"] = ProviderDefinition(
    kind="typesafe", label="TypeSafe", adapter="systemone",
    base_url=DECISION_TYPESAFE_BASE_URL, model=DECISION_TYPESAFE_MODEL,
    fields=(_API_KEY_FIELD,), purpose="decision",
)
# Each is its own account, never the conversation account of the same vendor or its key.
PROVIDER_DEFINITIONS["opencode_decision"] = ProviderDefinition(
    kind="opencode_decision", label="OpenCode", adapter="systemone",
    base_url=DECISION_OPENCODE_BASE_URL, model="jev-1.13",
    fields=(_API_KEY_FIELD,), purpose="decision",
)
PROVIDER_DEFINITIONS["cloudflare_decision"] = ProviderDefinition(
    kind="cloudflare_decision", label="Cloudflare", adapter="systemone",
    base_url=DECISION_CLOUDFLARE_BASE_URL, model="clef-flash",
    fields=(_CLOUDFLARE_ACCOUNT_FIELD, _API_KEY_FIELD),
    purpose="decision",
)
PROVIDER_DEFINITIONS["openai_decision"] = ProviderDefinition(
    kind="openai_decision", label="OpenAI", adapter="openai_decisions",
    base_url=DECISION_OPENAI_BASE_URL, model="gpt-6-luna",
    fields=(_API_KEY_FIELD,), purpose="decision",
)
# A System One server the operator runs, such as Ollama or llama.cpp; any model it serves may decide.
PROVIDER_DEFINITIONS["local_decision"] = ProviderDefinition(
    kind="local_decision", label="Local / System One", label_key="settings.providerLocalSystemOne",
    adapter="systemone", base_url="",
    fields=(_LOCAL_DECISION_URL_FIELD, _OPTIONAL_API_KEY_FIELD), purpose="decision",
)
# Microsoft Decision at the operator's Foundry resource; its models are the resource's Decision deployments.
PROVIDER_DEFINITIONS["azure_decision"] = ProviderDefinition(
    kind="azure_decision", label="Microsoft", adapter="systemone", base_url="",
    fields=(_AZURE_URL_FIELD, _API_KEY_FIELD), purpose="decision",
)
PROVIDER_DEFINITIONS["gemini_decision"] = ProviderDefinition(
    kind="gemini_decision", label="Google", adapter="gemini_decisions",
    base_url=DECISION_GEMINI_BASE_URL, model="gemini-decision-1",
    fields=(_API_KEY_FIELD,), purpose="decision",
)
# Perplexity's Decider, Liquid's d1, NVIDIA's Nemotron Decision, and every vendor's decision models
# through OpenRouter; each a company of its own, its model chosen apart.
PROVIDER_DEFINITIONS["perplexity_decision"] = ProviderDefinition(
    kind="perplexity_decision", label="Perplexity", adapter="systemone",
    base_url=DECISION_PERPLEXITY_BASE_URL, model="pplx-decider-v1.3",
    fields=(_API_KEY_FIELD,), purpose="decision",
)
PROVIDER_DEFINITIONS["liquid_decision"] = ProviderDefinition(
    kind="liquid_decision", label="Liquid", adapter="systemone",
    base_url=DECISION_LIQUID_BASE_URL, model="d1.3",
    fields=(_API_KEY_FIELD,), purpose="decision",
)
PROVIDER_DEFINITIONS["nvidia_decision"] = ProviderDefinition(
    kind="nvidia_decision", label="NVIDIA", adapter="systemone",
    base_url=DECISION_NVIDIA_BASE_URL, model="nvidia/nemotron-3.5-decision-8b",
    fields=(_API_KEY_FIELD,), purpose="decision",
)
PROVIDER_DEFINITIONS["openrouter_decision"] = ProviderDefinition(
    kind="openrouter_decision", label="OpenRouter", adapter="systemone",
    base_url=DECISION_OPENROUTER_BASE_URL, model="google/gemini-decision-2",
    fields=(_API_KEY_FIELD,), purpose="decision",
)


def provider_purpose(kind: str) -> str:
    definition = PROVIDER_DEFINITIONS.get(kind)
    return definition.purpose if definition else "unsupported"


# Compatibility projection of the typed registry for internal callers;
# it carries no independent provider facts.
_KINDS: dict[str, dict[str, Any]] = {
    kind: {
        "label": definition.label,
        "keyless": not any(field.id == "api_key" for field in definition.fields),
        "base_url": definition.base_url,
        "model": definition.model,
    }
    for kind, definition in PROVIDER_DEFINITIONS.items()
}


def _provider_catalog(purpose: str = "conversation") -> list[dict[str, Any]]:
    return [
        definition.public()
        for definition in sorted(PROVIDER_DEFINITIONS.values(), key=lambda item: item.label.lower())
        if definition.purpose == purpose
    ]


def _default_base_url(kind: str, endpoint_id: str | None = None) -> str:
    definition = PROVIDER_DEFINITIONS.get(kind)
    if definition is None:
        return ""
    if definition.endpoints:
        selected = endpoint_id or _STORED_DEFAULT_ENDPOINT.get(kind) or definition.endpoints[0].value
        return next(
            (choice.base_url or "" for choice in definition.endpoints if choice.value == selected),
            "",
        )
    return definition.base_url


def _default_model(kind: str) -> str:
    definition = PROVIDER_DEFINITIONS.get(kind)
    return definition.model if definition else ""


def _host_of(url: str) -> str:
    try:
        return urlparse(url).hostname or ""
    except ValueError:
        return ""


def _host_port_of(url: str) -> str:
    """The host of a URL with its port when it names one; "" when unparseable."""
    try:
        parsed = urlparse(url)
        port = parsed.port
    except ValueError:
        return ""
    host = parsed.hostname or ""
    if host and ":" in host:
        host = f"[{host}]"
    return f"{host}:{port}" if host and port else host


def _decision_account_name(inst: dict, instance_id: str, has_dupes: bool, shared_host: bool = False) -> str:
    """A decision account's name: its company alone, since the model shows beside it.

    The id tells two accounts apart; for local servers the address does, unless another
    account of the kind is on the same server.
    """
    kind = inst.get("kind", "")
    company = PROVIDER_DEFINITIONS[kind].label.split(" / ")[0]
    if not has_dupes:
        return company
    host = _host_port_of(inst.get("base_url", "")) if kind in AGENT_CHAT_LOCAL_SERVER_KINDS else ""
    return f"{company} ({instance_id[:8] if shared_host or not host else host})"


def _instance_name(inst: dict, has_dupes: bool, instance_id: str) -> str:
    """Disambiguate accounts using server-owned identity or endpoint metadata."""
    kind = inst.get("kind", "")
    label = _KINDS.get(kind, {}).get("label", kind)
    if kind == "local_openai":
        # Named by the software it runs, and by address only beside another account of this kind.
        server = _catalog_of(inst).get("server")
        parts = [part for part in (server if server in AGENT_CHAT_LOCAL_SERVER_NAMES else "",
                                   _host_port_of(inst.get("base_url", "")) if has_dupes else "") if part]
        return f"{label} ({', '.join(parts)})" if parts else label
    if not has_dupes:
        return label
    if kind in AGENT_CHAT_LOCAL_SERVER_KINDS:
        # One computer can run several servers, so the port tells them apart.
        host = _host_port_of(inst.get("base_url", ""))
        return f"{label} ({host})" if host else label
    if kind in ("qwen", "azure"):
        host = _host_of(inst.get("base_url", ""))
        return f"{label} ({host})" if host else label
    definition = PROVIDER_DEFINITIONS.get(kind)
    if definition is not None and definition.endpoints:
        endpoints = definition.endpoints
        endpoint_id = str(inst.get("endpoint_id") or _STORED_DEFAULT_ENDPOINT.get(kind) or endpoints[0].value)
        endpoint = next(
            (choice.label for choice in endpoints if choice.value == endpoint_id),
            endpoint_id,
        )
        return f"{label} ({endpoint})"
    return f"{label} ({instance_id[:8]})"


def _with_learned(inst: dict) -> dict:
    """Declared and probed capabilities, with unexpired learned refusals on top.

    A refusal expires here, on read; an unparseable timestamp counts as expired, which offers the
    control rather than hiding it.
    """
    # Expiry on read needs no timer, and a clock change cannot leave a stale record behind.
    caps = {model: dict(vals) for model, vals in (inst.get("capabilities") or {}).items()
            if isinstance(vals, dict)}
    learned = inst.get("learned") or {}
    if not isinstance(learned, dict):
        return caps
    cutoff = utcnow() - timedelta(days=AGENT_CHAT_LEARNED_REFUSAL_TTL_DAYS)
    for model, options in learned.items():
        if not isinstance(options, dict):
            continue
        for option, at in options.items():
            when = parse_datetime(at) if isinstance(at, str) else None
            if when is None or when < cutoff:
                continue
            if isinstance(option, str) and option.startswith(REFUSED_LEVEL_PREFIX):
                refused = caps.setdefault(model, {}).setdefault("refused_levels", [])
                if (level := option[len(REFUSED_LEVEL_PREFIX):]) and level not in refused:
                    refused.append(level)
                continue
            cap = AGENT_CHAT_LEARNABLE_OPTIONS.get(option)
            if cap is None:
                continue
            caps.setdefault(model, {})[cap] = False
    return caps


class DuplicateProviderError(ValueError):
    """Raised when an account with the same provider identity already exists."""

    def __str__(self) -> str:
        return "This provider account is already configured."


def _normalized_provider_url(value: object) -> str:
    """Normalize an endpoint URL (local servers, Qwen) for duplicate detection only."""
    raw = str(value or "").strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return raw.rstrip("/")
    if not parsed.scheme or not parsed.netloc:
        return raw.rstrip("/")
    hostname = (parsed.hostname or "").lower()
    try:
        port = parsed.port
    except ValueError:
        return raw.rstrip("/")
    netloc = hostname
    if port is not None:
        netloc = f"{netloc}:{port}"
    return urlunparse((
        parsed.scheme.lower(), netloc, parsed.path.rstrip("/"),
        parsed.params, parsed.query, parsed.fragment,
    )).rstrip("/")


def _provider_identity(kind: str, cfg: dict) -> tuple[str, str]:
    """Return the in-memory identity rejecting duplicate accounts; never stored or returned.

    The endpoint for a local server (with the model for a local decision server), the credential for most kinds, both for Qwen and endpoint-bound
    keys, and the resource with the credential for Azure (chat or decision). OpenCode keeps its credential across Zen and Console.
    """
    if kind == "local_decision":
        # One server holds several decision models, and each account is one of them.
        model = str(cfg.get("model") or "").strip().removesuffix(":latest")
        return kind, "\0".join((_normalized_provider_url(cfg.get("base_url")), model))
    if kind in AGENT_CHAT_LOCAL_SERVER_KINDS:
        return kind, _normalized_provider_url(cfg.get("base_url"))
    if kind in ("azure", "azure_decision"):
        # Every Azure AI host of one resource reaches the same deployments, so the resource name decides.
        host = _host_of(str(cfg.get("base_url") or "")).lower()
        resource = next((host[:-len(suffix)] for suffix in AGENT_CHAT_AZURE_HOST_SUFFIXES if host.endswith(suffix)), host)
        return kind, "\0".join((resource, str(cfg.get("api_key") or "").strip()))
    if kind == "qwen":
        return kind, "\0".join((
            _normalized_provider_url(cfg.get("base_url")),
            str(cfg.get("api_key") or "").strip(),
        ))
    definition = PROVIDER_DEFINITIONS.get(kind)
    if definition is not None and definition.endpoints and kind != "opencode":
        return kind, "\0".join((
            str(cfg.get("endpoint_id") or definition.endpoints[0].value),
            str(cfg.get("api_key") or "").strip(),
        ))
    return kind, str(cfg.get("api_key") or "").strip()


class AgentCliStore:
    """Provider accounts ("instances") in a dedicated Store, separate from access keys.

    Shape: {"instances": {"<id>": {"kind": str, "api_key"?: str, "base_url"?: str,
    "model": str}}}. Multiple instances of the same kind are allowed when their
    credentials or Ollama endpoints differ. Keys are write-only; list_instances()
    never returns a secret. A change the store could not write is withdrawn and raises
    DurableStorageError; what a provider reported is kept in memory for the next write.
    """

    def __init__(self, store: Store) -> None:
        self._store = store
        self._data: dict[str, dict] = {}
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []

    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call ``listener`` on the event loop after every saved change; returns its remover."""
        self._listeners.append(listener)

        def remove() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)
        return remove

    def _changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    @classmethod
    async def async_create(cls, hass: HomeAssistant) -> AgentCliStore:
        store: DurableStore[dict] = DurableStore(
            hass, AGENT_CHAT_SECRETS_STORAGE_VERSION, AGENT_CHAT_SECRETS_STORAGE_KEY, private=True, atomic_writes=True)
        inst = cls(store)
        raw = await store.async_load() or {}
        if isinstance(raw, dict) and isinstance(raw.get("instances"), dict):
            inst._data = raw["instances"]
        else:
            inst._data = {}
        return inst

    def _snapshot(self) -> dict[str, dict]:
        # Every change replaces fields of one account, so a copy two levels deep restores it.
        return {iid: dict(cfg) if isinstance(cfg, dict) else cfg for iid, cfg in self._data.items()}

    async def _save(self, before: dict[str, dict]) -> None:
        """Write every account; a failed write puts ``before`` back and raises DurableStorageError."""
        try:
            await self._store.async_save({"instances": self._data})
        except DurableStorageError:
            self._data = before
            raise
        self._changed()

    async def _save_learned(self) -> None:
        """Write what a provider reported; a failed write keeps it in memory for the next one."""
        try:
            await self._store.async_save({"instances": self._data})
        except DurableStorageError:
            _LOGGER.warning("Provider account details could not be saved; they are kept until the next save")
        self._changed()

    def get(self, instance_id: str) -> dict | None:
        cfg = self._data.get(instance_id)
        return dict(cfg) if isinstance(cfg, dict) else None

    def has_duplicate(self, kind: str, cfg: dict, *, exclude: str | None = None) -> bool:
        """Whether another stored account has the same provider endpoint or credential."""
        identity = _provider_identity(kind, cfg)
        return bool(identity[1]) and any(
            _provider_identity(inst.get("kind", ""), inst) == identity
            for iid, inst in self._data.items()
            if isinstance(inst, dict) and iid != exclude
        )

    async def add(self, kind: str, cfg: dict) -> str:
        async with self._lock:
            if self.has_duplicate(kind, cfg):
                raise DuplicateProviderError
            instance_id = uuid.uuid4().hex
            before = self._snapshot()
            self._data[instance_id] = {"kind": kind, **cfg}
            await self._save(before)
            return instance_id

    async def set_model(self, instance_id: str, model: str) -> bool:
        """Change one account's default model. False if the account is unknown.

        An empty model means automatic: the account follows its provider's newest model (see
        `model_selection`). Only the model is patchable.
        """
        # Automatic is the default because a model id goes stale on the provider's schedule, and
        # re-entering the API key is the wrong cost for that. The credential and base_url are what
        # the account is, and the add flow validates them.
        async with self._lock:
            cfg = self._data.get(instance_id)
            if not isinstance(cfg, dict):
                return False
            before = self._snapshot()
            if cfg.get("model") != model and provider_purpose(cfg.get("kind", "")) == "decision":
                cfg["decision_routing_revision"] = uuid.uuid4().hex
            cfg["model"] = model
            await self._save(before)
            return True

    async def set_decision_threshold(self, instance_id: str, value: float | None) -> bool:
        """Change one decision account's bar, or clear it with None. False if not a decision account."""
        async with self._lock:
            cfg = self._data.get(instance_id)
            if not isinstance(cfg, dict) or provider_purpose(cfg.get("kind", "")) != "decision":
                return False
            before = self._snapshot()
            if value is None:
                cfg.pop("decision_threshold", None)
            else:
                cfg["decision_threshold"] = value
            await self._save(before)
            return True

    async def set_tool_loading(self, instance_id: str, mode: str) -> bool:
        """Change one account's tool-loading setting. False if the account is unknown."""
        async with self._lock:
            cfg = self._data.get(instance_id)
            if not isinstance(cfg, dict):
                return False
            before = self._snapshot()
            cfg["tool_loading"] = mode
            await self._save(before)
            return True

    async def set_capabilities(
        self, instance_id: str, capabilities: dict, checked_at: str,
    ) -> bool:
        """Record what this account's provider declared, with when it was asked.

        Stored per account because one kind can differ by endpoint or key entitlement. The timestamp
        lets an operator judge an answer that has no invalidation signal. A probed fact the new
        answer does not mention is kept, because reading a catalogue does not retest it.
        """
        async with self._lock:
            cfg = self._data.get(instance_id)
            if not isinstance(cfg, dict):
                return False
            cfg["capabilities"] = _with_probed(_stored_capabilities(capabilities), cfg.get("capabilities"))
            cfg["capabilities_checked_at"] = checked_at
            await self._save_learned()
            return True

    async def set_catalog(
        self, instance_id: str, models: list[str], created: dict[str, float], checked_at: str,
        eligible: list[str] | None = None, remote: Any = (), server: str | None = None,
    ) -> bool:
        """Cache what the provider lists for this account; an empty listing is not recorded.

        `seen` accumulates every listed id, separating a retired model from a custom deployment the
        listing never held, which must be left alone. `remote` names listed models that run
        elsewhere (a local Ollama server's cloud models), which no automatic choice may take. `server` is
        the software a local server runs, kept only when it is one Phoenix names.
        """
        # The catalogue lets a request pick the newest model, or replace a retired one, without a
        # network call. An empty listing means the provider could not answer, not that every model
        # vanished.
        if not models:
            return False
        async with self._lock:
            cfg = self._data.get(instance_id)
            if not isinstance(cfg, dict):
                return False
            seen = [m for m in cfg.get("seen") or [] if isinstance(m, str)]
            known = set(seen)
            seen.extend(m for m in models if m not in known)
            cfg["seen"] = seen[-_MODEL_SEEN_LIMIT:]
            cfg["catalog"] = {
                "models": list(models),
                "created": {m: created[m] for m in models if m in created},
                "eligible": [m for m in eligible or [] if m in models],
                "remote": [m for m in models if m in set(remote or ())],
                "server": server if server in AGENT_CHAT_LOCAL_SERVER_NAMES else None,
                "checked_at": checked_at,
            }
            await self._save_learned()
            return True

    def _effective(self, cfg: dict) -> tuple[str, str]:
        catalog = _catalog_of(cfg)
        models = [m for m in catalog.get("models") or [] if isinstance(m, str)]
        eligible = [m for m in catalog.get("eligible") or [] if isinstance(m, str)] or list(models)
        # A model a real turn showed cannot call tools, or one announced for retirement, is no use
        # to automatic mode.
        caps = _with_learned(cfg)
        eligible = [m for m in eligible if (caps.get(m) or {}).get("tools") is not False
                    and (caps.get(m) or {}).get("deprecated") is not True]
        replacements = {m: row["replacement"] for m, row in caps.items()
                        if isinstance(row.get("replacement"), str)}
        return effective_model(
            cfg.get("kind", ""), str(cfg.get("model") or ""), models,
            [m for m in cfg.get("seen") or [] if isinstance(m, str)],
            catalog.get("created") if isinstance(catalog.get("created"), dict) else None,
            eligible or None, replacements,
            excluded=[m for m in catalog.get("remote") or [] if isinstance(m, str)],
        )

    async def record_refusal(self, instance_id: str, model: str, option: str, at: str) -> bool:
        """Remember that a real turn had this option refused for this model.

        Kept apart from `capabilities` and merged at read time, so this single observation can fade
        without corrupting durable declared and probed facts.
        """
        async with self._lock:
            cfg = self._data.get(instance_id)
            if not isinstance(cfg, dict) or not model:
                return False
            learned = dict(cfg.get("learned") or {})
            per_model = dict(learned.get(model) or {})
            per_model[option] = at
            learned[model] = per_model
            cfg["learned"] = learned
            await self._save_learned()
            return True

    async def delete(self, instance_id: str) -> None:
        async with self._lock:
            if instance_id in self._data:
                before = self._snapshot()
                del self._data[instance_id]
                await self._save(before)

    async def async_wipe(self) -> None:
        """Delete every provider account, including the recoverable API keys."""
        async with self._lock:
            before = self._snapshot()
            self._data = {}
            await self._save(before)

    def list_instances(self) -> list[dict]:
        """Configured accounts for the panel; never includes a key."""
        counts = Counter(inst.get("kind") for inst in self._data.values() if isinstance(inst, dict))
        hosts = Counter((inst.get("kind"), _host_port_of(inst.get("base_url", "")))
                        for inst in self._data.values() if isinstance(inst, dict))
        out = []
        for iid, inst in self._data.items():
            if not isinstance(inst, dict) or inst.get("kind") not in PROVIDER_DEFINITIONS:
                continue
            kind = inst.get("kind", "")
            decision = provider_purpose(kind) == "decision"
            model, replaced = self._effective(inst) if not decision else (inst.get("model", ""), "")
            catalog = _catalog_of(inst)
            out.append({
                "id": iid,
                "kind": kind,
                "name": _decision_account_name(inst, iid, counts[kind] > 1,
                                               hosts[(kind, _host_port_of(inst.get("base_url", "")))] > 1) if decision
                        else _instance_name(inst, counts[kind] > 1, iid),
                # The model a request would use now. `model_mode` says whether the
                # operator chose it ("fixed") or the account follows the provider's
                # newest ("auto"); `model_replaced_from` names a chosen model the
                # provider has since retired.
                "model": model,
                "model_mode": "fixed" if decision or inst.get("model") else "auto",
                "model_replaced_from": replaced or None,
                "models_checked_at": catalog.get("checked_at") or None,
                "base_url": inst.get("base_url", ""),
                "endpoint_id": inst.get("endpoint_id") or None,
                "tool_loading": _tool_loading(inst),
                **({"decision_threshold": decision_threshold(inst),
                    "decision_threshold_source": decision_threshold_source(inst)} if decision else {}),
                "capabilities": _with_learned(inst),
                "capabilities_checked_at": inst.get("capabilities_checked_at") or None,
            })
        # Two keys on one endpoint share everything a name is made of, so the ID tells them apart.
        names = Counter(row["name"] for row in out)
        for row in out:
            if names[row["name"]] > 1:
                base = row["name"].removesuffix(")")
                row["name"] = f"{base}{', ' if base != row['name'] else ' ('}{row['id'][:8]})"
        # Sort by the DISPLAY name, not the kind key: the panel dropdowns show
        # names, and the two diverge (kind "claude" displays as "Anthropic",
        # "chatgpt" as "OpenAI"), so keying on kind lists them out of order.
        out.sort(key=lambda x: (x["name"].lower(), x["id"]))
        return out

    def resolve(self, instance_id: str, model_override: str | None = None, *,
                purpose: str = "conversation") -> ProviderConfig | None:
        """Build a ProviderConfig for one instance, or None if it is unknown.

        The model may be empty (Ollama is added before a model is chosen); the
        chat endpoint checks for a model separately.
        """
        cfg = self.get(instance_id)
        if cfg is None:
            return None
        kind = cfg.get("kind", "")
        if kind not in PROVIDER_DEFINITIONS or provider_purpose(kind) != purpose:
            return None
        endpoint_id = str(cfg.get("endpoint_id") or "") or None
        base_url = (
            cfg.get("base_url") or _default_base_url(kind, endpoint_id) or ""
        ).rstrip("/")
        if not base_url:
            return None
        if model_override and purpose != "decision":
            # A per-surface or per-request choice (Voice, AI Task, the chat
            # dropdown) follows the same rule as the account's own: kept unless
            # the provider listed it before and has since retired it.
            model = self._effective({**cfg, "model": model_override})[0]
        elif model_override:
            model = model_override
        elif purpose == "decision":
            # A decision account is qualified against exact model ids, so it never
            # follows the provider's newest.
            model = str(cfg.get("model") or "") or _default_model(kind)
        else:
            model = self._effective(cfg)[0]
        model_caps = _with_learned(cfg).get(model) or {}
        vision = model_caps.get("vision") if isinstance(model_caps.get("vision"), bool) else None
        thinking_off = model_caps.get("thinking_off") if isinstance(model_caps.get("thinking_off"), str) else None
        effort = model_caps.get("effort") if isinstance(model_caps.get("effort"), bool) else None
        return ProviderConfig(
            kind=kind, model=model, base_url=base_url, api_key=cfg.get("api_key"),
            endpoint_id=endpoint_id, vision=vision, thinking_off=thinking_off, effort=effort,
            tool_loading=_tool_loading(cfg),
            decision_routing_revision=str(cfg.get("decision_routing_revision") or "") if purpose == "decision" else "",
            decision_threshold=decision_threshold(cfg) if purpose == "decision" else DECISION_MIN_CHOICE_PROBABILITY,
            decision_choice_limit=_choice_limit(model_caps) if purpose == "decision" else None,
            decision_keep_alive=purpose == "decision" and model_caps.get("keep_alive") is True,
            remote=model in (_catalog_of(cfg).get("remote") or []),
            deployment_model=model_caps.get("deployment_model") if isinstance(model_caps.get("deployment_model"), str) else None,
        )


def _choice_limit(model_caps: dict) -> int | None:
    """A learned choice limit within the formats Phoenix sends, or None."""
    value = model_caps.get("choice_limit")
    return value if type(value) is int and 2 <= value <= DECISION_LOCAL_PROBE_CHOICES else None


def decision_threshold(cfg: dict) -> float:
    """A decision account's stored bar; unset, its model's measured bar, else the general default."""
    if decision_threshold_source(cfg) == "set":
        return bounded_threshold(cfg.get("decision_threshold"))
    return model_threshold(cfg.get("model")) or bounded_threshold(None)


def decision_threshold_source(cfg: dict) -> str:
    """Where an account's bar comes from: `set` by the operator, `tested` for a measured model, else `untested`."""
    if bounded_threshold(cfg.get("decision_threshold")) == cfg.get("decision_threshold"):
        return "set"
    model = str(cfg.get("model") or "")
    # OpenRouter's free and floating (`~`) routes only observe, whatever bar their model has.
    if model.endswith(":free") or model.startswith("~"):
        return "untested"
    return "tested" if model_threshold(model) is not None else "untested"


def _tool_loading(cfg: dict) -> str:
    """An account's tool-loading setting; anything unrecognized reads as the default."""
    value = cfg.get("tool_loading")
    return value if value in AGENT_CHAT_TOOL_LOADING_MODES else AGENT_CHAT_TOOL_LOADING_DEFAULT


async def _get_secret_store(hass: HomeAssistant) -> AgentCliStore:
    """Lazily create and cache the secrets store on hass.data (not on PhoenixData)."""
    key = "_phoenix_agentcli_store"
    inst = hass.data.get(key)
    if isinstance(inst, AgentCliStore):
        return inst
    lock = hass.data.setdefault("_phoenix_agentcli_store_lock", asyncio.Lock())
    async with lock:
        inst = hass.data.get(key)
        if not isinstance(inst, AgentCliStore):
            inst = await AgentCliStore.async_create(hass)
            hass.data[key] = inst
        return inst


def loaded_account(hass: HomeAssistant, instance_id: str, model: str | None = None) -> ProviderConfig | None:
    """Resolve a loaded conversation account and model without loading storage or awaiting."""
    store = hass.data.get("_phoenix_agentcli_store")
    return store.resolve(instance_id, model) if isinstance(store, AgentCliStore) else None


def loaded_decision_account(hass: HomeAssistant, instance_id: str) -> ProviderConfig | None:
    """Resolve the current loaded account without loading storage or awaiting."""
    store = hass.data.get("_phoenix_agentcli_store")
    return store.resolve(instance_id, purpose="decision") if isinstance(store, AgentCliStore) else None


def decision_account_fingerprint(hass: HomeAssistant, instance_id: str) -> str | None:
    """Read an already-loaded decision account without exposing credentials in a plan."""
    cfg = loaded_decision_account(hass, instance_id)
    return hashlib.sha256(json.dumps(dataclasses.asdict(cfg), sort_keys=True).encode()).hexdigest() if cfg else None


async def async_wipe_agentcli_secrets(hass: HomeAssistant) -> None:
    """Erase stored provider accounts and API keys from disk, even if Agent Chat was never opened.
    """
    # The cached instance stays live but empty, so an open chat window loses its accounts at once.
    store = await _get_secret_store(hass)
    await store.async_wipe()
