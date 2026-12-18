"""Provider-neutral model selection: pick the newest model and map a retired id to its successor.

Phoenix ships no model id as a default, as one would rot. Each account caches the provider's
live catalogue, and from that alone ``best_model`` picks for automatic mode and ``successor``
maps a dropped id to the newest of its family, else of its tier.

Pure over ids and optional creation timestamps. The ranking is a heuristic, so it decides only
automatic mode and vanished ids; an explicit choice the provider lists is never overridden.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from .provider_constants import AGENT_CHAT_LOCAL_SERVER_KINDS

# Preference order of model tiers per provider kind, best first. Each entry is a
# regular expression searched in the lower-cased id. A model that matches no entry
# ranks after every model that matches one. These are tier WORDS a vendor uses for
# a product line (never a version number), so a new generation of the same line
# still ranks correctly without a Phoenix update.
TIER_PREFERENCES: dict[str, tuple[str, ...]] = {
    "claude": ("opus", "sonnet", "fable", "haiku"),
    # Sol is what OpenAI names its everyday model for agents, at a quarter of Astra's price; Terra and
    # Luna cost less again. A specialized configuration (-healthcare, -law) matches no tier.
    "chatgpt": (r"-sol(?:-\d{4}-\d{2}-\d{2})?$", r"-terra(?:-\d{4}-\d{2}-\d{2})?$",
                r"-luna(?:-\d{4}-\d{2}-\d{2})?$", r"-astra(?:-\d{4}-\d{2}-\d{2})?$"),
    "deepseek": (r"flash", r"pro"),
    # Google names Gemini 4 Hydrogen its default model and the upgrade from Flash.
    "gemini": (r"hydrogen", r"flash(?![-_]?lite)", r"pro", r"lite"),
    # Large 4 is what Mistral names to replace Medium.
    "mistral": ("large", "medium", "small"),
    "qwen": ("max", "plus", "flash"),
    "tencent": (r"^hy", r"^deepseek"),
    "openrouter": (r"anthropic/claude-opus(?!.*:free$)", r"anthropic/claude-sonnet(?!.*:free$)",
                   r"openai/gpt(?!.*:free$)", r"google/gemini(?!.*:free$)"),
    # A free variant is rate-limited and needs a funded account, so automatic mode never prefers one.
    "infron": (r"anthropic/claude-opus(?!.*:free$)", r"anthropic/claude-sonnet(?!.*:free$)",
               r"openai/gpt(?!.*:free$)", r"google/gemini(?!.*:free$)"),
    # The plain GLM model leads its line; flash variants are the fast tier.
    "zai": (r"^glm-[\d.]+$", r"-air(?:$|-)", r"-flash$", r"-flashx"),
    # Wonder is a preview at the highest price; Ember is Spark's lower-priced sibling.
    "meta": ("spark", "ember", "wonder"),
    # MiniMax's own models before the other vendors' models it also serves.
    "minimax": (r"^minimax-m",),
    # Groq's production line; everything else it lists is preview or enterprise-priced.
    "groq": (r"gpt-oss-120b", r"gpt-oss-20b"),
    # NVIDIA gives every row one creation time, so families with NIM tool calling lead.
    "nvidia": (r"nemotron", r"kimi", r"deepseek", r"glm", r"gpt-oss"),
    # Bedrock lists models a third party sells only once the account subscribes to them, and its own
    # Amazon models need nothing more, so automatic mode starts with those.
    "bedrock": (r"(?:^|\.)amazon\.",),
    # OpenCode gives every row one creation time too; the plain GLM model, not its flash tier.
    "opencode": (r"^glm-[\d.]+$",),
}

# How aggregators mark a free variant of a model.
FREE_MODEL_SUFFIX = ":free"

# The account kind whose models run on the operator's own server. Its cloud models
# (tagged "cloud" by Ollama) send everything to ollama.com, so no automatic choice
# takes one, and a retired model is replaced only within its family.
LOCAL_KIND = "ollama"
_OLLAMA_CLOUD_TAG_RE = re.compile(r":(?:[^:/]*-)?cloud$")

# Markers of a model the provider has not finished. A stable model always ranks
# ahead of one of these in the same tier.
_PRERELEASE_RE = re.compile(r"(?:^|[-_:/.])(?:preview|exp|experimental|beta|alpha|rc\d*|dev)(?:$|[-_:/.])")
# Speed variants of one model ("highspeed", "ultraspeed"). Same model, same
# generation, so the plain id wins a tie.
_VARIANT_RE = re.compile(r"(?:^|[-_:/.])(?:highspeed|ultraspeed)(?:$|[-_:/.])")
# A dated snapshot ("-2026-06-08", "-20251001", "-202606", "-0902") of a model that usually
# also exists undated; the undated id is the provider's current pointer.
_SNAPSHOT_RE = re.compile(r"(?:-\d{4}-\d{2}-\d{2}|-\d{8}|-\d{6}|-\d{4})$")
# A provider-maintained alias that follows its newest model. Preferring it lets
# the PROVIDER move the target without Phoenix noticing anything.
_LATEST_RE = re.compile(r"(?:^|[-_:/.])latest$")
# Kinds whose -latest aliases hide which model answers, so automatic mode prefers a named one:
# Gemini's gemini-flash-latest gets no thinking control and moves without notice.
_DEMOTED_ALIAS_KINDS = frozenset({"gemini"})
_VERSION_RUN_RE = re.compile(r"\d+")
_SPLIT_RE = re.compile(r"[-_:/\s]+")
# A parameter count or size ("70b", "8b", "27b") belongs to the family; a version
# ("3.8", "v4", "4o", "20251001") does not.
_SIZE_TOKEN_RE = re.compile(r"^\d+(?:\.\d+)?[bkmt]$")


def ollama_cloud_model(model_id: str) -> bool:
    """Whether an Ollama model name carries the cloud tag (``gpt-oss:120b-cloud``, ``glm-4.6:cloud``)."""
    return _OLLAMA_CLOUD_TAG_RE.search(model_id.lower()) is not None


def model_runs_at_home(kind: str, model: str, base_url: str | None = None, remote: bool = False) -> bool:
    """Whether a model runs on a server in the home: a local server kind, no cloud tag on the
    model, not one the server reported as running elsewhere (``remote``), and no public IP
    address as the server's host. A host name is taken at its word."""
    if kind not in AGENT_CHAT_LOCAL_SERVER_KINDS or remote or ollama_cloud_model(model):
        return False
    try:
        host = urlsplit(base_url).hostname if base_url else None
    except ValueError:
        return False
    try:
        return host is None or not ipaddress.ip_address(host).is_global
    except ValueError:
        return True


def family_key(model_id: str) -> str:
    """Return the id with every version and date stripped, so a successor shares its key.

    ``claude-opus-5-5-20260101`` becomes ``claude opus``. Size tokens stay, keeping
    ``llama-8b`` apart from ``llama-70b``.
    """
    parts: list[str] = []
    for token in _SPLIT_RE.split(model_id.lower()):
        if not token:
            continue
        if _SIZE_TOKEN_RE.match(token):
            parts.append(token)
            continue
        stripped = re.sub(r"[\d.]+", "", token)
        # Glued prefixes such as the "v" of "v4" carry no meaning once the digits
        # are gone.
        if stripped and stripped != "v":
            parts.append(stripped)
    return " ".join(parts)


def _tier(kind: str, model_id: str) -> int:
    lowered = model_id.lower()
    preferences = TIER_PREFERENCES.get(kind, ())
    for index, pattern in enumerate(preferences):
        if re.search(pattern, lowered):
            return index
    return len(preferences)


def _rank_key(
    kind: str, model_id: str, created: Mapping[str, float] | None,
) -> tuple[int, int, int, int, int, float, tuple[int, ...], str]:
    """Sort key where LARGER means more preferred."""
    lowered = model_id.lower()
    return (
        -_tier(kind, model_id),
        0 if _PRERELEASE_RE.search(lowered) else 1,
        0 if _VARIANT_RE.search(lowered) else 1,
        0 if _SNAPSHOT_RE.search(lowered) else 1,
        (-1 if kind in _DEMOTED_ALIAS_KINDS else 1) if _LATEST_RE.search(lowered) else 0,
        float((created or {}).get(model_id) or 0),
        tuple(int(run) for run in _VERSION_RUN_RE.findall(lowered)),
        model_id,
    )


def rank_models(
    kind: str, models: Sequence[str], created: Mapping[str, float] | None = None,
) -> list[str]:
    """The catalogue ordered most preferred first. Duplicates collapse."""
    unique = list(dict.fromkeys(m for m in models if isinstance(m, str) and m))
    return sorted(unique, key=lambda m: _rank_key(kind, m, created), reverse=True)


def best_model(
    kind: str, models: Sequence[str], created: Mapping[str, float] | None = None,
) -> str:
    """The preferred model of a catalogue, or "" when it is empty."""
    ranked = rank_models(kind, models, created)
    return ranked[0] if ranked else ""


def successor(
    kind: str, retired: str, models: Sequence[str],
    created: Mapping[str, float] | None = None,
) -> str:
    """The model that replaces a dropped id: its own family first, then its own named tier.

    "" when neither has a model, so the retired id stays and the account shows it as gone rather
    than switching to another tier at another price. A dropped ``:free`` id takes the best other
    free model, as nothing starts charging, and a local Ollama id only its own family.
    """
    family = family_key(retired)
    if retired.endswith(FREE_MODEL_SUFFIX):
        free = [m for m in models if m.endswith(FREE_MODEL_SUFFIX)]
        return best_model(kind, [m for m in free if family and family_key(m) == family] or free, created)
    same = [m for m in models if family and family_key(m) == family]
    tier = _tier(kind, retired)
    if same or kind == LOCAL_KIND or tier >= len(TIER_PREFERENCES.get(kind, ())):
        return best_model(kind, same, created)
    return best_model(kind, [m for m in models if _tier(kind, m) == tier], created)


def effective_model(
    kind: str, stored: str, catalogue: Sequence[str], seen: Sequence[str],
    created: Mapping[str, float] | None = None,
    eligible: Sequence[str] | None = None,
    replacements: Mapping[str, str] | None = None,
    excluded: Sequence[str] = (),
) -> tuple[str, str]:
    """Return the model a request should use, and the id it replaced ("" if none).
    Empty ``stored`` means the best eligible model. A stored id stays unless the provider
    listed it and then dropped it; an empty catalogue changes nothing. ``eligible`` narrows
    the pool only; ``excluded`` and a local server's cloud models never join it. ``replacements``
    holds the successor a provider named for a model.
    """
    skipped = set(excluded)
    pool = [m for m in (eligible if eligible else catalogue) if m not in skipped
            and not (kind == LOCAL_KIND and ollama_cloud_model(m))]
    if not stored:
        return best_model(kind, pool, created), ""
    if catalogue and stored not in catalogue and stored in seen:
        named = (replacements or {}).get(stored)
        replacement = (named if named in catalogue and named not in skipped
                       else successor(kind, stored, pool, created))
        return (replacement, stored) if replacement else (stored, "")
    return stored, ""
