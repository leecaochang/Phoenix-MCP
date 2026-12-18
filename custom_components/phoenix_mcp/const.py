"""Cross-cutting limits, modes, capability names and security memberships.

Imports only the standard library, and every shared table is read-only. Tables
with a single owning area live beside this module: routing_tables for command,
Decision Provider and tool routing, provider_constants for model providers,
catalog_templates for generated operator text, esphome_constants for ESPHome,
and template_limits for the disposable template worker.
"""

from collections.abc import Mapping
import datetime
import pathlib
import re
from types import MappingProxyType


# Phoenix's OWN operator-facing string catalogs (panel, notification, voice),
# deliberately NOT under translations/. hassfest validates translations/en.json
# against a closed set of Home Assistant categories and errors on any other
# top-level key, which fails the HACS submission; translations/ therefore holds
# only HA's own config and entity sections. Read by catalog_text._catalog_section and
# served to the panel by admin.settings.PhoenixAdminCatalogView.
CATALOGS_DIR = pathlib.Path(__file__).parent / "catalogs"

PHOENIX_VERSION = "3.0.0"
# Minimum supported HA release; runtime imports and boundaries are exercised at this floor.
MIN_HA_VERSION = "2026.11.0"
GITHUB_URL = "https://github.com/leecaochang/Phoenix-MCP"
# Phoenix MCP Pro, the edition built from this source without the Marketplace's limits.
PRO_GITHUB_URL = "https://github.com/leecaochang/Phoenix-MCP-Pro"
DOMAIN = "phoenix_mcp"
RUNTIME_READY_KEY = "phoenix_mcp_runtime_ready"
STORAGE_KEY = "phoenix_mcp"
STORAGE_VERSION = 6

CALENDAR_MAX_WINDOW_DAYS = 31
CALENDAR_MAX_EVENTS = 500
CALENDAR_RECEIPT_LIMIT = 200
CALENDAR_TIMEOUT_SECONDS = 30
CALENDAR_EVENT_MAX_BYTES = 32768
CALENDAR_RESULT_MAX_BYTES = 1048576

PROXY_TIMEOUT_SECONDS = 30
# How long a player that could not start a stream is refused another one before anything is sent.
STREAM_FAILURE_MEMORY_SECONDS = 3600
# create_backup holds the request until Home Assistant reports the backup finished,
# so the result can say where it landed and what failed. A configuration-only
# backup fits; one with add-ons can run longer and is then reported as started.
BACKUP_COMPLETION_WAIT_SECONDS = 45
# Backup agents that keep one backup per account, so a backup Phoenix MCP sent
# there would replace the operator's own. Matched on the agent ID's domain.
BACKUP_SINGLE_SLOT_AGENT_DOMAINS = frozenset({"cloud"})
# The agents that store a backup on Home Assistant's own disk, in the order
# create_backup prefers them when the backup settings name no location.
LOCAL_BACKUP_AGENT_IDS = ("hassio.local", "backup.local")
AUTHORING_REGISTRATION_TIMEOUT_SECONDS = 5.0
AUTHORING_REGISTRATION_POLL_SECONDS = 0.1
RELATIVE_VOLUME_MAX_CONCURRENCY = 8
RELATIVE_VOLUME_PLAN_VERSION = 1
APPROVAL_REASON_FORMAT_INCOMPATIBLE = "approval_format_incompatible"
# A Health plan's fix the operator switched off. Every other rejection that carries a reason carries
# the operator's own words, which ask for a modification.
APPROVAL_REASON_LEFT_OUT_OF_PLAN = "left_out_of_plan"
MAX_REQUEST_BODY_BYTES = 1_048_576
# Bounds the whole read, so a client that stops sending ends its own request.
MCP_BODY_READ_TIMEOUT_SECONDS = 30
# Longer than the MCP bound: Agent Chat bodies carry images over a home upload link.
ADMIN_BODY_READ_TIMEOUT_SECONDS = 120
MAX_BATCH_ITEMS = 50
# Storage collections use domain/create|update|delete and a domain_id target.
STORAGE_HELPER_TYPES = frozenset({
    "input_boolean", "input_number", "input_text", "input_select",
    "input_datetime", "input_button", "counter", "timer", "schedule",
    "zone", "tag", "person",
})
# HA merges an update into these stored items; every other storage helper is
# rebuilt from the update payload alone, so an omitted field would be reset.
STORAGE_HELPER_MERGING_TYPES = frozenset({"zone", "tag", "person"})
# Tag and person items store no icon; their entities take one only as an entity
# registry override. Every other storage helper stores an optional icon.
STORAGE_HELPER_ICON_TYPES = STORAGE_HELPER_TYPES - {"tag", "person"}
WS_REQUEST_CONTROL_FIELDS = frozenset({"id", "type"})
STORAGE_HELPER_REQUEST_FIELDS = WS_REQUEST_CONTROL_FIELDS | frozenset(
    f"{domain}_id" for domain in STORAGE_HELPER_TYPES
)
TOOL_INPUT_MAX_DEPTH = 64
TOOL_INPUT_MAX_NODES = 32768
SERVICE_TARGET_MAX_GROUPS = 32
SERVICE_TARGET_MAX_IDS = 1024
# One get_state call reads at most this many explicit entity IDs.
GET_STATE_MAX_IDS = 1024
# Rows one search_entities page returns at most: the largest set of entities one
# listing hands over, so also the most one get_history summary takes.
SEARCH_ENTITIES_MAX_LIMIT = 500
# get_history summary mode: Recorder rows per database page, rows one call may
# fold (so at most this many divided by the page size queries), wall-clock
# seconds before no further page starts, and states listed individually.
HISTORY_SUMMARY_PAGE_ROWS = 1000
HISTORY_SUMMARY_MAX_ROWS = 20000
HISTORY_SUMMARY_MAX_SECONDS = 10.0
HISTORY_SUMMARY_MAX_STATES = 50
# A summary of several entities: the wall-clock seconds after which no further
# entity's scan starts (each scan keeps its own row and time budget within that).
# How many rows one result holds is set by TOOL_RESULT_MAX_BYTES, not a count.
HISTORY_SUMMARY_BATCH_SECONDS = 20.0
# States listed per entity in that call; the rest are combined, so a numeric
# sensor's hundreds of distinct values do not crowd out the other entities.
HISTORY_SUMMARY_MANY_MAX_STATES = 5
# Most entities a get_history summary ranked by state changes returns ("which changed most").
HISTORY_TOP_TRANSITIONS_MAX = 50
# Statistics window reads one get_statistics call over several entities runs at
# once: Recorder's database executor has four workers (its pool of five less the
# recorder thread's), so more would only queue.
RECORDER_PARALLEL_READS = 4
# Offset-paged registry and calendar reads.
DEVICE_LIST_DEFAULT_LIMIT = 100
DEVICE_LIST_MAX_LIMIT = 500
INTEGRATION_LIST_DEFAULT_LIMIT = 100
INTEGRATION_LIST_MAX_LIMIT = 500
STATISTIC_SEARCH_DEFAULT_LIMIT = 50
STATISTIC_SEARCH_MAX_LIMIT = 200
CALENDAR_EVENTS_DEFAULT_LIMIT = 100
# get_todo_items pages items across lists like calendar events.
TODO_ITEMS_DEFAULT_LIMIT = 100
TODO_ITEMS_MAX_LIMIT = 500
TODO_TIMEOUT_SECONDS = 15
# find_available_actions include_fields bounds per service.
SERVICE_FIELDS_MAX = 40
SERVICE_FIELD_MAX_OPTIONS = 30
# A script field's example or default deeper than this reads as the redaction sentinel.
SERVICE_FIELD_VALUE_MAX_DEPTH = 16
# Why an action row says unavailable when this capability is denied (find_available_actions).
CAPABILITY_DENIED_REASONS = MappingProxyType({
    "cap_restart": "requires restart capability",
    "cap_notify": "requires notifications capability",
    "cap_broadcast": "requires broadcast capability",
    "cap_esphome_flash": "requires ESPHome flash capability",
    "cap_physical_control": "requires physical control capability",
    "cap_registry_write": "requires registry write capability",
    "cap_scene_write": "requires scene write capability",
    "cap_service_response": "requires service response capability",
})
SERVICE_FIELD_MAX_DESCRIPTION = 160
# How much of Home Assistant's reason for a failed call reaches the agent.
SERVICE_FAILURE_TEXT_MAX = 300
# An unknown label or category refusal lists at most this many valid IDs.
REGISTRY_ID_HINT_MAX = 50
# Integration INFO/DEBUG records kept in memory for get_logs source=integration_debug.
DEBUG_CAPTURE_CAPACITY = 1000
# The wide capture of every integration keeps its own ring, so a busy integration never pushes out
# the records a key raised for itself.
DEBUG_CAPTURE_WIDE_CAPACITY = 1000
DEBUG_CAPTURE_MAX_CHARS = 2000
# How often a running capture checks that the level Phoenix raised is still the one Home Assistant holds.
DEBUG_CAPTURE_RECHECK_SECONDS = 10
LOG_DETAIL_STALE_MESSAGE = "Invalid or stale log detail reference. Restart the query."
# call_service reports at most this many target states after the call.
SERVICE_RESULT_STATES_MAX = 20
# Authoring results name at most this many unresolvable references.
REFERENCE_WARNING_MAX = 20
# list_files, and get_yaml_config on a directory: entries per page.
LIST_FILES_DEFAULT_LIMIT = 500
LIST_FILES_MAX_LIMIT = 1000
# get_yaml_config on a directory looks at no more files than this before it stops and says so.
YAML_DIR_SCAN_MAX = 5000
# Nested stack cards checked for list shape before a dashboard write.
LAYOUT_SHAPE_MAX_DEPTH = 10
# One patch_dashboard call applies at most this many changes under one approval.
PATCH_DASHBOARD_MAX_CHANGES = 20
# The cards an approval stores for Review to draw, before and after, and their characters
# together. A card past either bound is shown in the diff alone.
DASHBOARD_PREVIEW_MAX_CARDS = 10
DASHBOARD_PREVIEW_MAX_CHARS = 200_000
# A dashboard layout read is scrubbed this many levels deep; anything deeper is
# returned as the redaction placeholder and reported, never silently emptied.
DASHBOARD_SCRUB_MAX_DEPTH = 100
# A layout's recovery snapshot holds anything that read can show, one level down
# inside the snapshot's own envelope.
CONFIG_RECOVERY_LAYOUT_MAX_DEPTH = DASHBOARD_SCRUB_MAX_DEPTH + 1
# Every other recovery snapshot, matching redaction.redact_structure.
CONFIG_RECOVERY_MAX_DEPTH = 25
# Typed objects under these keys are nested cards for get_dashboard_config search.
DASHBOARD_CARD_CONTAINER_KEYS = frozenset({"card", "cards", "custom_fields", "states"})
DASHBOARD_SEARCH_CRITERION_MAX = 200
DASHBOARD_SEARCH_MAX_MATCHES = 50
DASHBOARD_SEARCH_MATCHED_VALUES = 5
DASHBOARD_SEARCH_VALUE_CHARS = 200
DASHBOARD_SEARCH_MAX_WARNINGS = 20
TEMPLATE_FAILURE_MESSAGES = MappingProxyType({
    "syntax": "Template syntax error",
    "undefined": "Template runtime error: undefined variable or attribute. Check the name and use a default for missing values.",
    "division": "Template runtime error: division by zero. Check the divisor before dividing.",
    "value": "Template runtime error: invalid value. Check filter inputs and supply a valid default for conversions.",
    "type": "Template runtime error: incompatible value types or arguments. Check the operation and its inputs.",
    "security": "Template runtime error: access blocked by the template sandbox.",
    "runtime": "Template runtime error. Check the expression and its inputs.",
    "output": "Template output exceeded its size limit. Reduce the rendered output.",
    "surrogate": "Template output contains a lone surrogate character, which cannot be returned. Remove it from the rendered text.",
    "memory": "Template rendering exhausted its memory budget. Reduce the template workload.",
    "recursion": "Template rendering exceeded its recursion limit. Reduce nested or recursive calls.",
    "worker": "Template worker failed. Check Phoenix diagnostics.",
})

ACCESS_KEY_PREFIX = "phx_"
ACCESS_KEY_HEX_LENGTH = 64
ACCESS_KEY_LENGTH = len(ACCESS_KEY_PREFIX) + ACCESS_KEY_HEX_LENGTH

ACCESS_KEY_NAME_REGEX = re.compile(r"^[A-Za-z0-9_\-]{3,32}$")

# The access key fields an update may change, capabilities aside.
ACCESS_KEY_MUTABLE_FIELDS = frozenset({
    "name", "pass_through", "use_assist_exposure", "announce_all_tools", "confirm_inline_wait_seconds",
    "rate_limit_requests", "rate_limit_burst", "persona", "notes", "oauth_enabled",
})

# OAuth sign-in: an optional second way to present an access key, for apps that
# cannot send a header. Tokens are opaque secrets stored only as SHA-256 hashes.
OAUTH_SECRET_HEX_LENGTH = 64
OAUTH_ACCESS_TOKEN_PREFIX = "phxo_"
OAUTH_REFRESH_TOKEN_PREFIX = "phxr_"
OAUTH_CODE_PREFIX = "phxc_"
OAUTH_ACCESS_TOKEN_LENGTH = len(OAUTH_ACCESS_TOKEN_PREFIX) + OAUTH_SECRET_HEX_LENGTH
OAUTH_REFRESH_TOKEN_LENGTH = len(OAUTH_REFRESH_TOKEN_PREFIX) + OAUTH_SECRET_HEX_LENGTH
OAUTH_CODE_LENGTH = len(OAUTH_CODE_PREFIX) + OAUTH_SECRET_HEX_LENGTH
OAUTH_GRANTS_STORAGE_KEY = "phoenix_mcp_oauth_grants"
OAUTH_GRANTS_STORAGE_VERSION = 1
OAUTH_RESOURCE_PATH = "/api/phoenix-mcp"
OAUTH_ISSUER_PATH = "/api/phoenix-mcp/oauth"
OAUTH_PANEL_PATH = "/phoenix-mcp/oauth"
# Where a request from Phoenix's MCP view carries the sign-in it was authenticated by.
OAUTH_GRANT_REQUEST_KEY = "phoenix_mcp_oauth_grant_id"
# And the moment the access token it presented stops being accepted.
OAUTH_TOKEN_UNTIL_REQUEST_KEY = "phoenix_mcp_oauth_token_until"
OAUTH_ACCESS_TOKEN_TTL_SECONDS = 3600
# A replaced refresh or access token keeps working this long, so a retried or
# concurrent refresh does not end the sign-in. One refresh token may be used up to
# OAUTH_REFRESH_USES_MAX times inside it (each retry adds a sibling), while fewer than
# OAUTH_REFRESH_SIBLINGS_MAX refresh tokens are current; any further use, or any use after
# the grace, is reuse and ends the sign-in. Three uses cover three concurrent refreshes or
# two lost responses.
OAUTH_REFRESH_GRACE_SECONDS = 60
OAUTH_REFRESH_USES_MAX = 3
OAUTH_REFRESH_SIBLINGS_MAX = 3
OAUTH_RETIRED_TOKENS_MAX = 8
# Hex characters of a refresh token naming its sign-in, so a token that fell off the
# retired list is still recognised as reuse.
OAUTH_REFRESH_FAMILY_HEX_LENGTH = 16
OAUTH_CODE_TTL_SECONDS = 60
OAUTH_REQUEST_TTL_SECONDS = 600
OAUTH_WINDOW_SECONDS = 600
OAUTH_PENDING_MAX = 32
OAUTH_PENDING_PER_ADDRESS_MAX = 4
OAUTH_ADDRESS_REQUESTS_PER_MINUTE = 30
OAUTH_TRACKED_ADDRESSES_MAX = 256
# A well-formed access key that is unknown, revoked or expired is logged per client address:
# the first refusal at once, later ones as one count per window, for this many addresses.
REFUSED_KEY_LOG_WINDOW_SECONDS = 600
REFUSED_KEY_TRACKED_ADDRESSES_MAX = 256
OAUTH_MAX_GRANTS_PER_ACCESS_KEY = 10
OAUTH_MAX_GRANTS = 100
OAUTH_URL_MAX_LENGTH = 2048
OAUTH_STATE_MAX_LENGTH = 512
OAUTH_CLIENT_NAME_MAX_LENGTH = 80
OAUTH_FORM_MAX_BYTES = 16 * 1024
# Bounds the whole token or revoke form read, like MCP_BODY_READ_TIMEOUT_SECONDS.
OAUTH_FORM_READ_TIMEOUT_SECONDS = 10
OAUTH_CLIENT_METADATA_MAX_BYTES = 32 * 1024
OAUTH_CLIENT_METADATA_TIMEOUT_SECONDS = 5
# Credentials an OAuth endpoint refuses to read from a query string.
OAUTH_QUERY_SECRETS = frozenset({"code", "code_verifier", "refresh_token", "token", "access_token"})
OAUTH_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
DEFAULT_RATE_LIMIT_REQUESTS = 60
DEFAULT_RATE_LIMIT_BURST = 10

# Administrator notes on an access key: advisory prose added to the agent's
# instructions on every surface, so the bound also caps their prompt cost.
ACCESS_KEY_NOTES_MAX_LENGTH = 2000

# Access key settings presets (named snapshots of an access key's full configuration,
# switchable from the panel; gated by settings.access_key_presets_enabled).
MAX_PRESETS_PER_ACCESS_KEY = 8
PRESET_NAME_MAX_LENGTH = 40
DEFAULT_PRESET_NAME = "Default preset"

FLUSH_INTERVAL = datetime.timedelta(minutes=5)
EXPIRY_CHECK_INTERVAL = datetime.timedelta(minutes=1)
SENSOR_PUSH_INTERVAL = datetime.timedelta(hours=1)
# Coalescing window for per-request sensor state writes (update_access_key_counter):
# the first request after a flush schedules one write this many seconds out and
# further requests ride it, so a busy access key produces at most one state_changed
# per window instead of one per request.
SENSOR_WRITE_DEBOUNCE_SECONDS = 5

AUDIT_LOG_MAXLEN = 10000
# The menus behind two settings: the admin API refuses anything else and a stored
# value outside them is reset on load, so one list has to serve both.
AUDIT_LOG_MAXLENS = frozenset({100, 1000, 5000, 10000})
AUDIT_FLUSH_INTERVALS = frozenset({0, 5, 10, 15, 30, 60})
AUDIT_STORAGE_KEY = "phoenix_mcp_audit"
AUDIT_STORAGE_VERSION = 1
# audit_flush_interval is stored and exposed in minutes (not seconds).
# Valid values: 0 (disable periodic flush), 5, 10, 15, 30, 60.

# Configuration version history. Immutable before/after snapshots of
# agent-driven create/edit/delete of automations, scripts, scenes, and helpers,
# with admin-only rollback. Stored separately from access keys so the schema versions
# evolve independently.
VERSION_STORAGE_KEY = "phoenix_mcp_versions"
VERSION_STORAGE_VERSION = 1
CONFIG_RECOVERY_STORAGE_KEY = "phoenix_mcp_config_recovery"
# The secret every content hash Phoenix hands out is keyed with, saved so hashes survive a restart.
CONTENT_HASH_KEY_STORAGE_KEY = "phoenix_mcp_hash_key"
CONTENT_HASH_KEY_STORAGE_VERSION = 1
# The one-time choice to keep settings when Phoenix is next removed (removal.py), and how long it lasts.
KEEP_SETTINGS_STORAGE_KEY = "phoenix_mcp_keep_settings"
KEEP_SETTINGS_STORAGE_VERSION = 1
KEEP_SETTINGS_WINDOW = datetime.timedelta(days=1)
CONFIG_RECOVERY_SNAPSHOT_PREFIX = CONFIG_RECOVERY_STORAGE_KEY + ".snapshot."
CONFIG_RECOVERY_MAX_RECORDS = 256
CONFIG_RECOVERY_MAX_BYTES = 1_048_576
CONFIG_RECOVERY_RETENTION_DAYS = 30
CONFIG_RECOVERY_PER_RESOURCE = 20
CONFIG_RECOVERY_SWEEP_INTERVAL = datetime.timedelta(seconds=30)
CONFIG_RECOVERY_SWEEP_BATCH = 4
CONFIG_RECOVERY_OBSERVATION_TIMEOUT = 5
CONFIG_RECOVERY_APPROVAL_CAP = "__configuration_recovery__"
CONFIG_RECOVERY_APPROVAL_ACCESS_KEY = "__configuration_recovery__"
CONFIG_RECOVERY_UNRESOLVED = frozenset({"prepared", "dispatching", "partial", "unknown"})
# Template's config flow type menu. Keep this in sync with the supported HA
# Template platforms; _flow_step_body intersects it with the installed flow's
# actual menu, so a type missing from an older supported HA release is omitted.
TEMPLATE_RECOVERY_TYPES = frozenset({
    "alarm_control_panel", "binary_sensor", "button", "cover", "device_tracker",
    "event", "fan", "image", "light", "lock", "number", "select", "sensor",
    "switch", "update", "vacuum", "weather",
})
# Static authoring analysis never renders against HA. Unknown syntax/functions
# refuse rather than guessing their dependencies.
HELPER_TEMPLATE_MAX_CHARS = 8192
HELPER_TEMPLATE_MAX_NODES = 512
HELPER_TEMPLATE_MAX_DEPTH = 32
HELPER_TEMPLATE_STATE_FUNCTIONS = frozenset({
    "states", "state_attr", "is_state", "is_state_attr", "has_value",
})
HELPER_TEMPLATE_STATE_PROPERTIES = frozenset({
    "entity_id", "state", "name", "domain", "object_id", "state_with_unit",
    "last_changed", "last_updated", "last_reported",
})
HELPER_TEMPLATE_PURE_FUNCTIONS = frozenset({
    "float", "int", "bool", "min", "max",
    "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sqrt",
    "log", "average", "median", "clamp", "wrap", "remap",
    "now", "utcnow", "today_at", "as_datetime", "as_local", "as_timestamp",
    "timedelta", "strptime", "iif", "is_number",
})
HELPER_TEMPLATE_TIME_FUNCTIONS = frozenset({
    "now", "utcnow", "today_at", "as_datetime", "as_local", "timedelta", "strptime",
})
HELPER_TEMPLATE_TIME_METHODS = frozenset({
    "replace", "strftime", "isoformat", "timestamp", "date", "time",
    "weekday", "isoweekday", "total_seconds",
})
HELPER_TEMPLATE_TIME_ATTRIBUTES = frozenset({
    "year", "month", "day", "hour", "minute", "second", "microsecond", "days", "seconds",
})
HELPER_TEMPLATE_PURE_FILTERS = frozenset({
    "float", "int", "bool", "string", "abs", "round", "min", "max",
    "sum", "average", "median", "sqrt", "log", "sin", "cos", "tan",
    "lower", "upper", "title", "capitalize", "trim", "replace",
    "default", "d", "length", "count", "first", "last", "list", "join",
    "to_json", "from_json", "iif", "is_number", "format",
    "regex_replace", "regex_match", "regex_search", "regex_findall", "regex_findall_index",
})
HELPER_TEMPLATE_PURE_TESTS = frozenset({
    "defined", "undefined", "none", "boolean", "true", "false", "number",
    "integer", "float", "string", "mapping", "sequence", "iterable",
    "even", "odd", "divisibleby", "equalto", "eq", "ne", "lt", "le", "gt", "ge", "in",
    "is_number", "match", "search",
})
# String methods, allowed on any receiver except a states.* path, whose state
# objects stay out of reach; read a value with states() first.
HELPER_TEMPLATE_STRING_METHODS = frozenset({
    "strip", "lstrip", "rstrip", "removeprefix", "removesuffix", "split",
    "startswith", "endswith", "replace", "lower", "upper",
})
HELPER_TEMPLATE_NODE_TYPES = frozenset({
    "Template", "Output", "TemplateData", "Const", "List", "Tuple", "Dict", "Pair",
    "Add", "Sub", "Mul", "Div", "FloorDiv", "Mod", "Pow", "Neg", "Pos",
    "And", "Or", "Not", "Compare", "Operand", "CondExpr", "Concat", "Keyword",
    "Call", "Filter", "Test", "Name", "Getattr", "Getitem", "If",
    "Assign", "AssignBlock", "For",
})
# Per-resource FIFO retention: the newest N versions per (resource_type,
# resource_id) are kept; older ones are evicted on write.
MAX_VERSIONS_PER_RESOURCE = 20
# Resource types eligible for version history. VersionStore.record raises on anything absent
# and _record_version swallows that, so a missing type silently loses its rollback path.
# Adding a _record_version call site means adding the type here and to the frontend contract
# list.
VERSIONED_RESOURCE_TYPES = frozenset(
    {"automation", "script", "scene", "helper", "dashboard", "entity", "device",
     "blueprint", "energy", "config_entry", "area", "floor", "label", "category", "statistic"}
)

# Dashboard card catalog. Which Lovelace cards this instance can actually render,
# harvested by the panel frontend and cached here so the MCP tool surface can
# answer which cards exist before an agent authors one. It MUST be harvested in a
# browser: a card's type strings frequently do not exist as literals in its
# minified bundle (some card sets build their type names by string concatenation
# at runtime), so parsing the JS on disk finds only a fraction of a real catalog
# and silently misses the most-used card sets. window.customCards is the registry
# HA's own card picker reads, and only a browser that imported the resources has it.
CARD_CATALOG_STORAGE_KEY = "phoenix_mcp_card_catalog"
CARD_CATALOG_STORAGE_VERSION = 1
# Bounds on an ingest payload. The catalog is admin-supplied and third-party
# shaped, so every dimension is capped before it reaches .storage.
MAX_CARD_CATALOG_ENTRIES = 500
MAX_CARD_STUB_CONFIG_BYTES = 2000
MAX_CARD_CATALOG_FAILURES = 50
# HA's own card types: the card picker's core cards plus the Energy cards. A bare
# type in this set is a built-in card, available without any harvest.
# It follows the current HA card picker; a type an older HA lacks only misses its
# built-in answer.
BUILTIN_CARD_TYPES = frozenset({
    "alarm-panel", "alert", "area", "button", "calendar", "clock", "conditional", "date",
    "distribution", "entities", "entity", "entity-filter", "gauge", "glance", "grid", "heading",
    "history-graph", "horizontal-stack", "humidifier", "iframe", "light", "logbook", "map",
    "markdown", "media-control", "picture", "picture-elements", "picture-entity",
    "picture-glance", "plant-status", "sensor", "shortcut", "statistic", "statistics-graph",
    "thermostat", "tile", "todo-list", "vertical-stack", "weather-forecast",
    "energy-compare", "energy-carbon-consumed-gauge", "energy-date-selection",
    "energy-devices-graph", "energy-distribution", "energy-gas-graph", "energy-grid-balance",
    "energy-grid-neutrality-gauge", "energy-sankey", "energy-self-sufficiency-gauge",
    "energy-solar-consumed-gauge", "energy-solar-graph", "energy-sources-table",
    "energy-usage-graph", "energy-water-graph", "water-flow-sankey", "water-sankey",
    "gas-flow-sankey", "gas-sankey", "timer-list",
})
# A Voice model call that has sent nothing after this long is abandoned and the
# speaker hears that the provider is too slow, instead of waiting out the
# silent-stream bound. A healthy provider starts its stream within seconds.
VOICE_FIRST_REPLY_SECONDS = 30
# The most of one reply a speaker hears, about ten minutes of speech. Past it nobody is
# listening, and Markdown stripping runs on the event loop for each turn.
VOICE_MAX_SPOKEN_CHARS = 8000

# Server-owned conversation behavior values. These are persisted settings rather
# than provider options: every provider receives the same prompt contract, and
# invalid or retired values fall back safely when older storage is loaded.
CONVERSATION_STYLE_DIRECT = "direct"
CONVERSATION_STYLE_WARM = "warm"
CONVERSATION_STYLE_CALM_GUIDE = "calm_guide"
CONVERSATION_STYLE_LIVELY = "lively"
CONVERSATION_STYLE_TECHNICAL = "technical"
CONVERSATION_STYLE_EXPLANATORY = "explanatory"
CONVERSATION_STYLE_SARCASTIC = "sarcastic"
CONVERSATION_STYLE_CAVEMAN = "caveman"
CONVERSATION_STYLE_PIRATE = "pirate"
CONVERSATION_STYLE_BUTLER = "butler"
CONVERSATION_STYLE_SHAKESPEAREAN = "shakespearean"
CONVERSATION_STYLE_DRAMA_QUEEN = "drama_queen"
CONVERSATION_STYLE_GRUMPY_TEENAGER = "grumpy_teenager"
CONVERSATION_STYLE_NATURE_DOCUMENTARY = "nature_documentary"
CONVERSATION_STYLE_STARSHIP_COMPUTER = "starship_computer"
CONVERSATION_STYLE_NOIR_DETECTIVE = "noir_detective"
# Character voices that do not carry over into other languages: a reply in any
# other language uses Direct instead, and their spoken sentences exist only in English.
ENGLISH_ONLY_CONVERSATION_STYLES = frozenset({
    CONVERSATION_STYLE_SARCASTIC,
    CONVERSATION_STYLE_CAVEMAN,
    CONVERSATION_STYLE_PIRATE,
    CONVERSATION_STYLE_BUTLER,
    CONVERSATION_STYLE_SHAKESPEAREAN,
    CONVERSATION_STYLE_DRAMA_QUEEN,
    CONVERSATION_STYLE_GRUMPY_TEENAGER,
    CONVERSATION_STYLE_NATURE_DOCUMENTARY,
    CONVERSATION_STYLE_STARSHIP_COMPUTER,
    CONVERSATION_STYLE_NOIR_DETECTIVE,
})
CONVERSATION_STYLES = frozenset({
    CONVERSATION_STYLE_DIRECT,
    CONVERSATION_STYLE_WARM,
    CONVERSATION_STYLE_CALM_GUIDE,
    CONVERSATION_STYLE_LIVELY,
    CONVERSATION_STYLE_TECHNICAL,
    CONVERSATION_STYLE_EXPLANATORY,
}) | ENGLISH_ONLY_CONVERSATION_STYLES
DETAIL_LEVEL_CONCISE = "concise"
DETAIL_LEVEL_BALANCED = "balanced"
DETAIL_LEVEL_DETAILED = "detailed"
DETAIL_LEVELS = frozenset({
    DETAIL_LEVEL_CONCISE,
    DETAIL_LEVEL_BALANCED,
    DETAIL_LEVEL_DETAILED,
})

# Assist bridge (assist_api.py): a registered llm.API exposes the bound access key's
# scoped tool surface to HA's native Assist/voice conversation agents.
# Sentinel client_ip so Assist-driven tool calls are attributable in the audit
# log without a core change to _dispatch_mcp (mirrors AGENT_CHAT_CLIENT_IP).
ASSIST_CLIENT_IP = "assist"
# Sentinel client_ip for the Phoenix MCP voice agent (voice_agent.py): Phoenix MCP registered as
# HA's conversation agent, running its own model loop. Distinct from ASSIST_CLIENT_IP
# (the llm.API bridge, which uses HA's model) for audit clarity; both suppress the
# stale-tools advisory since each rebuilds its tool list every turn.
VOICE_AGENT_CLIENT_IP = "voice"
# Sentinel client_ip for the Phoenix MCP AI Task entity (ai_task.py): Phoenix MCP registered as an
# HA AITaskEntity, running its own model loop for ai_task.generate_data. Distinct
# from the voice/assist sentinels for audit clarity; suppresses the stale-tools
# advisory like the others (it rebuilds its tool list every task).
AI_TASK_CLIENT_IP = "ai_task"
# Global rules (rules.py): one rule per domain, integration, area, device or entity, for every
# access key. No rule anywhere on an entity's chain reads as Allow.
RULES_STORAGE_KEY = "phoenix_mcp_rules"
# hass.data key of the process-wide DurableState; it outlives an unload of the config entry.
DURABLE_STATE_KEY = "phoenix_mcp_durable_state"
RULES_STORAGE_VERSION = 1
RULE_ALLOW = "allow"
RULE_CONFIRM = "confirm"
RULE_READ_ONLY = "read_only"
RULE_HIDE = "hide"
# Higher is stricter. A rule never loosens an access key: it is combined with the key's grant.
RULE_STRICTNESS: Mapping[str, int] = MappingProxyType({
    RULE_ALLOW: 0, RULE_CONFIRM: 1, RULE_READ_ONLY: 2, RULE_HIDE: 3,
})
RULE_MODES = frozenset(RULE_STRICTNESS)
# The levels a rule is set at, most specific first; the first one with a rule decides.
# A device level covers the device and then, for a child device, its main parent.
RULE_LEVELS: tuple[str, ...] = ("entities", "devices", "areas", "integrations", "domains")
# Where an unreadable rules file puts every entity: nothing changes until it is repaired.
RULE_LEVEL_UNREADABLE = "unreadable"
# Sentinel cap_name on an approval a Confirm rule asked for. It is not a capability, so approval
# re-validation skips effective_cap() for it, which would refuse an unknown name.
RULE_CONFIRM_CAP = "rule_confirm"
# Executor that re-runs a service call a Confirm rule held, once approved. Registered beside the
# tool executors but never dispatchable from the tool router.
RULE_APPROVED_EXECUTOR = "call_service_rule_approved"
# The rules a new rules file starts with.
RULE_STARTER: Mapping[str, Mapping[str, str]] = MappingProxyType({
    "domains": MappingProxyType({"lock": RULE_CONFIRM, "alarm_control_panel": RULE_CONFIRM}),
})

# The optional guardrail buttons are qualified at the supported base release. Their separate
# gate also retains frontend availability checks because they depend on DOM shape.
RULE_BUTTONS_MIN_HA = MIN_HA_VERSION

SENSITIVE_ATTRIBUTES = frozenset({
    "entity_picture",
    # A media player's proxy URL carrying its access token.
    "entity_picture_local",
    "stream_url",
    "access_token",
    "still_image_url",
})

# Substrings (matched case-insensitively against a key name) that mark a value as
# sensitive regardless of which integration produced it. Such values are dropped
# from state attributes and replaced with "<redacted>" in service-response and
# event data. Defense in depth: third-party integrations can surface secrets
# (tokens, passwords, API keys) under arbitrary attribute/response keys that the
# fixed SENSITIVE_ATTRIBUTES list does not name. Over-redaction is the safe
# failure mode here, so the substrings are matched liberally.
SENSITIVE_KEY_SUBSTRINGS = frozenset({
    "password", "secret", "api_key", "apikey", "access_token",
    "auth_token", "authorization", "credential", "private_key",
    "token", "session", "community",
    "access_key_value", "access_key_hash", "accesskeyvalue", "accesskeyhash",
    "passphrase", "passcode", "passkey", "pincode", "pin_code",
    "wifi_key", "wifikey", "wpa_key", "wpakey", "encryption_key", "encryptionkey",
    "network_key", "networkkey", "pre_shared_key", "preshared_key", "presharedkey",
    "shared_key", "signing_key", "ssh_key", "license_key", "licensekey",
    "passwd", "pwd", "bearer",
    # Credentials under ordinary names: API, account and Z-Wave network keys.
    "consumer_key", "sp_dc",
    "s0_legacy_key", "s2_access_control_key", "s2_authenticated_key", "s2_unauthenticated_key",
})
# Credentials whose names are ordinary words inside other names (cookies_enabled, steam_appid,
# user_keyboard_layout, author, oauth_client_id), so they mark a secret only as the whole key: a
# cookie is a session, a Pushover user key and app ID an account, and a bare auth holds a login
# (scrape's and ntfy's auth sections, a requests auth tuple).
SENSITIVE_WHOLE_KEYS = frozenset({"cookie", "cookies", "set_cookie", "user_key", "appid", "auth"})
# Too short to match as substrings ("ping", "shipping", "upskill", "bypass", "pwm"), so these
# mark a secret only as the final word of a key name, as in wpa_psk, door-pin, mqtt_pass or wifi_pw.
SENSITIVE_KEY_FINAL_WORDS = frozenset({"pin", "psk", "pass", "pw"})
# Credential suffixes also catch integration-prefixed secrets without treating
# access_key_name and access_key_id metadata as credential values. Tuya's local key (local_key,
# localKey) opens the device on the network.
SENSITIVE_KEY_SUFFIXES = ("access_key", "accesskey", "local_key", "localkey")
# Credentials to Home Assistant itself, masked by readers (logs, YAML reads, traces) but not
# sensitive keys: an automation keeps its webhook ID through authoring and recovery copies,
# which refuse a sensitive key. Matched as the end of a key name, after the is_sensitive_key folding.
READER_CREDENTIAL_KEYS = ("webhook_id",)

# The placeholder every redacting reader substitutes for a value the key may not see. Named
# so a write path can refuse to persist it (`tool_common.redaction_sentinel_path`), as a
# config read is lossy and an echo would store the placeholder as real configuration. The
# redacting producers spell the literal inline, deliberately, and must keep emitting this
# value.
REDACTION_SENTINEL = "<redacted>"
# Every placeholder a redacting reader writes: the sentinel and its kinds (<redacted-entity>,
# <redacted-host> and the rest). A write path refuses any of them.
REDACTION_PLACEHOLDER_RE = re.compile(r"<redacted(?:-[a-z]+)?>")

# Domain-aware "lean" view for get_state: without `fields` or `detailed`, a state narrows to
# entity_id, state, LEAN_ALWAYS_ATTRS and the domain's attributes below. Selection runs
# after scrubbing, so it cannot reveal a scrubbed value.
#
# An allowlist of HA's canonical attributes per domain: an unlisted attribute is omitted,
# and the fix is to add it here. Excluded on purpose: large blobs, long free text, *_list
# capability attributes and location coordinates. Names are HA's own (counter uses
# minimum/maximum), so re-verify on upgrades.
LEAN_ALWAYS_ATTRS = ("friendly_name",)

DOMAIN_IMPORTANT_ATTRIBUTES: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "light": ("brightness", "color_mode", "color_temp_kelvin", "rgb_color", "effect",
              "supported_color_modes"),
    "climate": ("current_temperature", "temperature", "target_temp_high", "target_temp_low",
                "min_temp", "max_temp", "current_humidity", "hvac_action", "hvac_mode",
                "hvac_modes", "preset_mode", "fan_mode", "swing_mode"),
    "media_player": ("media_title", "media_artist", "source", "volume_level", "is_volume_muted",
                     "media_content_type", "media_position", "media_duration", "app_name"),
    "cover": ("current_position", "current_tilt_position", "device_class"),
    "valve": ("current_position", "device_class"),
    "fan": ("percentage", "preset_mode", "oscillating", "direction"),
    "sensor": ("device_class", "unit_of_measurement", "state_class"),
    "binary_sensor": ("device_class",),
    "lock": ("changed_by",),
    "alarm_control_panel": ("changed_by",),
    "vacuum": ("battery_level", "fan_speed", "status"),
    "humidifier": ("current_humidity", "humidity", "mode"),
    "water_heater": ("current_temperature", "temperature", "operation_mode"),
    "weather": ("temperature", "humidity", "wind_speed"),
    "device_tracker": ("source_type",),
    "number": ("min", "max", "step", "mode", "unit_of_measurement"),
    "select": ("options",),
    "switch": ("device_class",),
    "update": ("installed_version", "latest_version", "in_progress", "update_percentage", "title"),
    "timer": ("duration", "remaining", "finishes_at"),
    "sun": ("elevation", "next_dawn", "next_dusk", "next_rising", "next_setting"),
    "automation": ("last_triggered", "mode", "current", "max"),
    "script": ("last_triggered", "mode", "current", "max", "last_action"),
    "input_number": ("min", "max", "step", "mode"),
    "input_select": ("options",),
    "input_text": ("min", "max", "pattern", "mode"),
    "counter": ("minimum", "maximum", "step"),
    "calendar": ("message", "start_time", "end_time", "all_day", "location"),
    "remote": ("current_activity",),
})

BLOCKED_DOMAINS = frozenset({"phoenix_mcp"})

HIGH_RISK_DOMAINS = frozenset({
    "homeassistant",
    "recorder",
    "system_log",
    "hassio",
    "backup",
    "notify",
    "persistent_notification",
    "mqtt",
})

DUAL_GATE_SERVICES = frozenset({
    "homeassistant/restart",
    "homeassistant/stop",
})
# Music Assistant library reads name a config entry instead of an entity target
# and only return a response. call_service admits them with cap_service_response
# when the access key can read an entity of that Music Assistant entry.
MUSIC_ASSISTANT_DOMAIN = "music_assistant"
MUSIC_ASSISTANT_LIBRARY_SERVICES = frozenset({
    "music_assistant/search",
    "music_assistant/get_library",
})
# Services that interrupt a speaker with an announcement. Write on the speaker is
# not enough; they also need cap_broadcast, as HassBroadcast does. tts.speak and the
# legacy tts.<engine>_say services play through media_player.play_media with announce.
ANNOUNCEMENT_SERVICES = frozenset({
    "assist_satellite/announce",
    "assist_satellite/ask_question",
    "assist_satellite/start_conversation",
    "music_assistant/play_announcement",
    "tts/speak",
})
# tts.speak targets a tts entity and names its speakers in a data field, the one secondary
# target field Phoenix models: each named player joins the resolved target list, so WRITE,
# group, guardrails and approval binding all judge it, and dispatch hands it back to this field.
TTS_SPEAK_SERVICE = "tts/speak"
TTS_SPEAK_ENGINE_DOMAIN = "tts"
TTS_SPEAK_PLAYER_DOMAIN = "media_player"
TTS_SPEAK_PLAYER_FIELD = "media_player_entity_id"
# Home Assistant's generic services act on an entity of any domain. Listed so they
# stay available when service descriptions cannot be read; every other service is
# bound to its targets by what its own description declares.
CROSS_DOMAIN_SERVICES = frozenset({
    "homeassistant/turn_on",
    "homeassistant/turn_off",
    "homeassistant/toggle",
    "homeassistant/update_entity",
})
# call_service reaches these no-target services by capability alone, so it is
# announced to an access key holding one of them even without entity write scope.
CALL_SERVICE_NO_TARGET_CAPS = ("cap_restart", "cap_yaml_edit")

SCRIPT_ENTITY_SERVICES = frozenset({"turn_on", "turn_off", "toggle"})
# Governed by the entity itself, never looked through as a group, though a scene publishes
# its members in the attribute a group uses.
PRIMARY_ENTITY_DOMAINS = frozenset({"automation", "scene", "script"})
RUNTIME_SERVICE_GUIDANCE = MappingProxyType({
    "automation/trigger": "Run actions now; skip_condition defaults to true. Does not enable future triggers.",
    "automation/turn_on": "Enable future triggers without running actions now.",
    "automation/turn_off": "Disable future triggers; stop_actions defaults to true and also stops running actions.",
    "automation/toggle": "Toggle whether future triggers are enabled.",
    "script/turn_on": "Start the script without waiting for its sequence to finish; pass inputs in variables.",
    "script/turn_off": "Stop all running executions. The script remains available to run again.",
    "script/toggle": "Start an idle script or stop its running executions.",
    "scene/turn_on": "Activate the scene; later member effects run under Home Assistant.",
    "tts/speak": "Speak on the media players named in media_player_entity_id; every one needs write access, and the call needs the broadcast capability.",
})

# Core HA services that take no target: they re-read YAML configuration domain-wide, and
# their schemas reject the explicit entity_id list Phoenix always sends. A dedicated
# no-target branch calls them with bare service_data, gated on cap_yaml_edit. A conservative
# list of stable core reloads, to re-verify on upgrades. homeassistant/reload_config_entry
# is excluded, as it needs the entry's own scope and only reload_integration runs it.
NO_TARGET_SERVICES = frozenset({
    "homeassistant/reload_all",
    "homeassistant/reload_core_config",
    "automation/reload",
    "script/reload",
    "scene/reload",
    "input_boolean/reload",
    "input_button/reload",
    "input_number/reload",
    "input_text/reload",
    "input_select/reload",
    "input_datetime/reload",
    "template/reload",
    "group/reload",
    "zone/reload",
    "person/reload",
    "schedule/reload",
    "timer/reload",
})

# Capability modes. An access key's per-capability state is one of these three values.
CAP_DENY = "deny"
CAP_ALLOW = "allow"
CAP_CONFIRM = "confirm"
CAP_MODES = frozenset({CAP_DENY, CAP_ALLOW, CAP_CONFIRM})
CAP_GRANT_TRANSITIONS = frozenset({(CAP_DENY, CAP_CONFIRM), (CAP_DENY, CAP_ALLOW), (CAP_CONFIRM, CAP_ALLOW)})

# Canonical list of all capability names. Every cap_* field on AccessKeyRecord
# must appear here. Adding a new cap is a three-step change: add to this list,
# add to CAPABILITY_TIERS, and update the persona table in personas.py.
CAPABILITY_NAMES = (
    "cap_config_read",
    "cap_camera_read",
    "cap_template_render",
    "cap_log_read",
    "cap_log_control",
    "cap_search",
    "cap_registry_read",
    "cap_traces",
    "cap_diagnostics",
    "cap_broadcast",
    "cap_notify",
    "cap_service_response",
    "cap_automation_write",
    "cap_script_write",
    "cap_blueprint_write",
    "cap_scene_write",
    "cap_helper_write",
    "cap_calendar_write",
    "cap_physical_control",
    "cap_restart",
    "cap_integration_write",
    "cap_integration_reconfigure",
    "cap_lovelace_write",
    "cap_registry_write",
    "cap_radio_write",
    "cap_energy_write",
    "cap_statistics_write",
    "cap_dashboard_resources",
    "cap_backup",
    "cap_filesystem",
    "cap_yaml_edit",
    "cap_esphome_yaml",
    "cap_esphome_flash",
)

# Tiers drive UI grouping and which capabilities offer Confirm.
# Read and Everyday tiers are deny/allow only; the others support Confirm.
CAPABILITY_TIERS: Mapping[str, str] = MappingProxyType({
    "cap_config_read": "read",
    "cap_camera_read": "read",
    "cap_template_render": "read",
    "cap_log_read": "read",
    "cap_log_control": "system",
    "cap_search": "read",
    "cap_registry_read": "read",
    "cap_traces": "read",
    "cap_diagnostics": "read",
    "cap_broadcast": "everyday",
    # Messages reach people's phones and screens: an agent could spam or
    # impersonate, so it sits with the other actions on the household.
    "cap_notify": "system",
    "cap_service_response": "everyday",
    "cap_automation_write": "config_write",
    "cap_script_write": "config_write",
    "cap_blueprint_write": "config_write",
    "cap_scene_write": "config_write",
    "cap_helper_write": "config_write",
    "cap_calendar_write": "config_write",
    "cap_physical_control": "system",
    "cap_restart": "system",
    "cap_integration_write": "system",
    "cap_integration_reconfigure": "system",
    "cap_lovelace_write": "system",
    "cap_registry_write": "system",
    "cap_radio_write": "system",
    # Energy dashboard preferences: instance-wide dashboard configuration, so it
    # sits with cap_lovelace_write rather than in config_write, which holds the
    # things that define BEHAVIOUR (automations, scripts, scenes). Nothing here
    # actuates a device; a wrong write costs you the Energy setup, not the house.
    "cap_energy_write": "system",
    # Recorder statistics repairs rewrite or delete long-term history, the data the Energy
    # dashboard and history graphs read. Separate from cap_registry_write, so granting renames
    # never grants deleting history; a deleted statistic is restored from a saved copy.
    "cap_statistics_write": "system",
    # Dashboard resources are the JavaScript and CSS files every browser loads
    # when it opens a dashboard, so registering a JavaScript file runs code
    # with the viewing person's Home Assistant session. That is why it is separate from
    # cap_lovelace_write and sits in the irreversible tier. A layout is not inert either:
    # cards render templates, run custom card code and fetch URLs with each viewer's
    # authority, so a layout write adding or changing such content, or any custom: card,
    # needs approval even under Allow (tools/lovelace.py _active_items).
    "cap_dashboard_resources": "irreversible",
    "cap_backup": "irreversible",
    # Both are reads of configuration the operator owns; cap_yaml_edit also gates
    # the no-target reload services that apply that configuration.
    "cap_filesystem": "read",
    "cap_yaml_edit": "system",
    # Device YAML reads plus Device Builder work (validate, compile, jobs, logs)
    # that touches no device; putting firmware on hardware is cap_esphome_flash.
    "cap_esphome_yaml": "everyday",
    # Flashing is not config authoring: it actuates hardware, and a bad image can
    # leave a device unreachable until someone reaches it with a cable. It sits
    # with cap_radio_write, its nearest sibling in consequence.
    "cap_esphome_flash": "system",
})

# Capabilities for which Confirm is a meaningful third state.
# UI hides the Confirm option for caps not in this set.
CONFIRM_AVAILABLE_CAPS = frozenset({
    "cap_notify",
    "cap_automation_write",
    "cap_script_write",
    "cap_blueprint_write",
    "cap_scene_write",
    "cap_helper_write",
    "cap_calendar_write",
    "cap_physical_control",
    "cap_restart",
    "cap_integration_write",
    "cap_integration_reconfigure",
    "cap_log_control",
    "cap_lovelace_write",
    "cap_registry_write",
    "cap_radio_write",
    "cap_energy_write",
    "cap_statistics_write",
    "cap_dashboard_resources",
    "cap_backup",
    "cap_yaml_edit",
    "cap_esphome_flash",
})

# Capabilities that never run without a person's approval: Allow is not offered,
# and a stored Allow reads as Confirm. A dashboard resource runs in every viewer's
# browser, so an agent, or a prompt injection reaching one, must not add it unreviewed.
CONFIRM_ONLY_CAPS = frozenset({"cap_dashboard_resources"})

# Capabilities ALWAYS evaluated regardless of pass_through state.
# All other capabilities are bypassed (treated as "allow") when pass_through is True,
# except that "confirm" is honored even for non-exempt caps under pass_through
# (admin's intent to gate is preserved). See capability.effective_cap.
PASS_THROUGH_EXEMPT_CAPS = frozenset({
    "cap_notify",
    "cap_camera_read",
    "cap_restart",
    "cap_physical_control",
    "cap_automation_write",
    "cap_script_write",
    "cap_blueprint_write",
    "cap_log_read",
    "cap_log_control",
    "cap_scene_write",
    "cap_helper_write",
    "cap_calendar_write",
    "cap_integration_write",
    "cap_integration_reconfigure",
    "cap_lovelace_write",
    "cap_registry_write",
    "cap_radio_write",
    "cap_energy_write",
    "cap_statistics_write",
    "cap_dashboard_resources",
    "cap_backup",
    "cap_filesystem",
    "cap_yaml_edit",
    "cap_esphome_yaml",
    "cap_esphome_flash",
    # HEALTH_SECURITY_FIX_CAP: only a Health grant holds it; pass-through never turns its absence into Allow.
    "cap_security_repair",
})

# Non-administrator and unidentified household ingress cannot use admin tools.
# These capabilities still require the bound access key's ordinary gates.
HOUSEHOLD_CAPABILITIES = frozenset({
    "cap_search", "cap_physical_control", "cap_broadcast", "cap_service_response", "cap_registry_read",
})
HOUSEHOLD_ADMIN_TOOLS = frozenset({"get_audit_summary", "get_approval_status", "wait_for_approval"})

# Zigbee2MQTT bridge API. Phoenix MCP talks to Z2M over its MQTT request/response
# topics (<base>/bridge/request/... answered on <base>/bridge/response/...)
# and retained state topics (<base>/bridge/info, <base>/bridge/devices).
# The base topic is Z2M's default; a custom base_topic install would need
# this changed. Version-sensitive surface (shapes verified against Z2M 2.x).
Z2M_BASE_TOPIC = "zigbee2mqtt"
Z2M_REQUEST_TIMEOUT_SECONDS = 30.0
# Home Assistant sends new MQTT subscriptions after a short cooldown; a request waits this long for its
# reply topic to be subscribed before publishing.
MQTT_SUBSCRIBE_WAIT_SECONDS = 5.0
Z2M_RETAINED_READ_TIMEOUT_SECONDS = 5.0
# How long a Zigbee write's read-back waits for the backend to report the change.
ZIGBEE_CONFIRM_SECONDS = 3.0
# How long turning on Zigbee2MQTT availability waits for Zigbee2MQTT to restart and report back.
ZIGBEE2MQTT_RESTART_WAIT_SECONDS = 180.0
# Messages Zigbee2MQTT holds for the MQTT broker before Health calls it a backlog.
ZIGBEE2MQTT_MQTT_BACKLOG_MIN = 50
# Allowance between the requested join window and the end Zigbee2MQTT reports.
ZIGBEE_PERMIT_END_TOLERANCE_SECONDS = 10
# A topology request actively queries each router. Zigbee2MQTT documents ten seconds to two
# minutes, but a real 72-device mesh with 15 routers took longer, so the ordinary 30-second
# radio timeout would turn healthy meshes into false failures. The tool call holds while it
# waits, so the wait matches the ESPHome build wait (ESPHOME_BUILDER_JOB_WAIT_SECONDS): under
# the 240 s at which Claude's connectors end a tool call. A Zigbee2MQTT map that finishes
# later is still caught (ZIGBEE_TOPOLOGY_LATE_SECONDS) and Health keeps it (health/mesh.py).
ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS = 230.0
# After a scan stops waiting, how long the map Zigbee2MQTT still finishes is caught and kept.
ZIGBEE_TOPOLOGY_LATE_SECONDS = 600.0
# A Matter map refresh asks every node for its Thread neighbours again; sleepy devices answer
# only when they wake, so the wait is three minutes before it is reported as still running.
MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS = 180.0
# A Matter re-interview reads every attribute of one node; a sleepy one waits for its wake-up.
MATTER_INTERVIEW_TIMEOUT_SECONDS = 120.0
# Z-Wave links, judged from the statistics Z-Wave JS keeps (zwave_radio.py): an RSSI at or below this
# is near the noise floor, and a link that lost this share of the commands sent to it, once enough
# were sent to tell, is failing. The controller is dropping messages when its drops, NAKs, CANs and
# ACK timeouts reach this share of what it sent, once it has sent enough.
ZWAVE_WEAK_RSSI_DBM = -85
ZWAVE_FAILING_SHARE = 0.15
ZWAVE_FAILING_MIN_COMMANDS = 50
ZWAVE_CONTROLLER_DROP_SHARE = 0.05
ZWAVE_CONTROLLER_MIN_MESSAGES = 500
# A Z-Wave re-interview of a battery device waits for its wake-up; a route rebuild for one device
# asks its neighbours again; the neighbor read keeps the radio off for its whole run.
ZWAVE_INTERVIEW_TIMEOUT_SECONDS = 120.0
ZWAVE_ROUTES_TIMEOUT_SECONDS = 120.0
ZWAVE_NEIGHBORS_TIMEOUT_SECONDS = 120.0

# Proxy diagnostics snapshots (proxy_diagnostics.py). Nearby Bluetooth devices
# heard within the age limit, newest first; a busy street can advertise hundreds.
PROXY_NEARBY_MAX_DEVICES = 50
PROXY_NEARBY_MAX_AGE_SECONDS = 300
PROXY_NEARBY_MAX_SERVICE_UUIDS = 8
PROXY_DISCOVERED_MAX_FLOWS = 50
PROXY_SERIAL_MAX_PORTS = 64
PROXY_TEXT_MAX_CHARS = 120
# Device options are a local config write, not a sleepy-device operation. Give
# the correlated response a short window, then verify the retained config.
Z2M_DEVICE_OPTIONS_RESPONSE_TIMEOUT_SECONDS = 5.0

# Pending-approval queue limits.
MAX_PENDING_APPROVALS_PER_ACCESS_KEY = 100
# Of those, what one Home Assistant user may queue through Voice, Assist or AI Task, so a household
# member cannot take every slot of a shared key.
MAX_PENDING_APPROVALS_PER_HOUSEHOLD_USER = 10
APPROVAL_DEFAULT_TTL_SECONDS = 3600
APPROVAL_SWEEP_INTERVAL = datetime.timedelta(minutes=5)

# How many approvals one batch-approve request may carry. A REQUEST-DURATION
# bound, not a review-policy one: admin.approvals._approve_approval runs each
# executor INLINE inside the admin's HTTP request (the same constraint that makes
# ESPHome builds enqueue a job instead), so a batch's wall time is the sum of its
# tools' and an unbounded one would hold a connection open for minutes and read
# as a hang. Set well above any realistic hand-selected batch.
MAX_BATCH_APPROVALS = 50

# Diff size limits for approval records.
MAX_DIFF_INLINE_BYTES = 100_000
MAX_PREVIEW_ENTITY_IDS = 500

# Persona identifiers. Definitions live in personas.py.
PERSONA_READ_ONLY = "read_only"
PERSONA_VOICE_ASSISTANT = "voice_assistant"
PERSONA_AUTOMATION_BUILDER = "automation_builder"
PERSONA_POWER_USER = "power_user"
PERSONA_HOME_ADMIN = "home_admin"
PERSONA_CUSTOM = "custom"
PERSONA_HOME_COMPANION = "home_companion"
# Gentle starter persona: reads plus service calls, physical control gated to
# confirm. Seeded by the onboarding wizard and also offered in the normal picker.
PERSONA_NEW_USER = "new_user"
# Dashboard/UI work: reads + registry + dashboard write; filesystem confirm for
# theme and custom-card assets. No device control.
PERSONA_DASHBOARD_DESIGNER = "dashboard_designer"
# Routine upkeep: full reads + diagnostics + backups; restart gated to confirm.
# No config authoring or device control.
PERSONA_MAINTENANCE = "maintenance"
# ESPHome device work: diagnostic reads, device-YAML reads and Device Builder
# work, with flashing gated to confirm. No entity control, no configuration
# authoring. Seeds caps only, so the admin still scopes the entity tree to the
# ESPHome devices.
PERSONA_ESPHOME = "esphome"
PERSONA_NAMES = frozenset({
    PERSONA_HOME_COMPANION,
    PERSONA_READ_ONLY,
    PERSONA_VOICE_ASSISTANT,
    PERSONA_AUTOMATION_BUILDER,
    PERSONA_POWER_USER,
    PERSONA_HOME_ADMIN,
    PERSONA_NEW_USER,
    PERSONA_DASHBOARD_DESIGNER,
    PERSONA_MAINTENANCE,
    PERSONA_ESPHOME,
    PERSONA_CUSTOM,
})

# Domains whose services require cap_physical_control even when pass_through is
# True: irreversible or safety-relevant physical actions. The gate covers the whole
# domain rather than a list of service names, so a service added later is gated too.
# Used by call_service and by the native Hass* action tools (HassTurnOn/Off, HassSetPosition) to physical-gate targets
# the same way call_service gates the underlying domain services, so a valve is
# gated whether it is actuated via valve/open_valve or via HassTurnOn.
PHYSICAL_GATE_DOMAINS = frozenset({"lock", "alarm_control_panel", "cover", "valve"})
# A service outside those domains is gated when a resolved target lies in one, so
# nuki.lock_n_go needs the capability on a lock. These raw command services filter on the
# integration, not the entity: any entity of a device reaches its lock, so they are physical
# whatever the target. Read from every core services.yaml; re-verify on HA upgrades.
PHYSICAL_COMMAND_SERVICES = frozenset({
    "isy994/send_node_command",
    "isy994/send_raw_node_command",
    "isy994/set_zwave_parameter",
    "zwave_js/bulk_set_partial_config_parameters",
    "zwave_js/invoke_cc_api",
    "zwave_js/multicast_set_value",
    "zwave_js/set_config_parameter",
    "zwave_js/set_value",
})
# The installer of an update entity: firmware reaches every entity of the device, whichever
# integration owns it, so the guardrails judge them all. An ESPHome one also needs cap_esphome_flash.
UPDATE_INSTALL_SERVICE = "update/install"
# Services whose effect belongs to the device, not the entity they name. The guardrails judge every
# entity of the device and its children, and the call runs on all of them or not at all.
WHOLE_DEVICE_SERVICES = PHYSICAL_COMMAND_SERVICES | {UPDATE_INSTALL_SERVICE}
# Services that save a camera or image picture to a file or folder the call names, so each is a
# picture read too.
PICTURE_FILE_SERVICES = frozenset({
    "blink/save_recent_clips", "blink/save_video", "camera/record", "camera/snapshot", "image/snapshot",
    "reolink/snapshot_past",
})
# Services that put content only the caller knows into a host file: an agent can write the file on the
# device first. call_service refuses them.
HOST_FILE_REFUSED_SERVICES = frozenset({"androidtv/download"})
# The fields that name a host file the service only reads, which may exist and must lie in a folder Home
# Assistant allows. Every other field that names a host file is judged as a file the call writes.
HOST_FILE_READ_FIELDS = MappingProxyType({
    "androidtv/upload": frozenset({"local_path"}),
    "color_extractor/turn_on": frozenset({"color_extract_path"}),
    "local_file/update_file_path": frozenset({"file_path"}),
    **{f"telegram_bot/{service}": frozenset({"file"}) for service in (
        "edit_message_media", "send_animation", "send_document", "send_media_group", "send_photo", "send_sticker",
        "send_video", "send_voice")},
})
# Fields that read like a host file and are not one: a file on the device, the name an attachment shows.
HOST_FILE_IGNORED_FIELDS = MappingProxyType({
    "androidtv/upload": frozenset({"device_path"}), "ntfy/publish": frozenset({"filename"}),
    "smtp/send_message": frozenset({"filename"}),
})
# What a saved automation, script or blueprint may not gain without a person's review, whatever
# its capability's mode. These run code, reach the host, replace software, move the home, raise
# every logger, or open a file wherever a saved template points, and a saved config runs as
# Home Assistant, past every check call_service makes.
REVIEWED_ACTION_DOMAINS = frozenset({"hassio", "pyscript", "python_script", "rest_command", "shell_command"})
REVIEWED_ACTION_SERVICES = DUAL_GATE_SERVICES | PICTURE_FILE_SERVICES | HOST_FILE_REFUSED_SERVICES | {
    UPDATE_INSTALL_SERVICE, "downloader/download_file", "homeassistant/set_location",
    "homematicip_cloud/dump_hap_config", "local_file/update_file_path", "logger/set_default_level", "minio/get",
    "telegram_bot/download_file",
}
# What a raw command or an ESPHome device action can operate on a device, so a key sending one
# needs write access to each. Buttons, numbers, selects and texts drive the device too.
DEVICE_ACTUATOR_DOMAINS = PHYSICAL_GATE_DOMAINS | {
    "button", "climate", "fan", "humidifier", "lawn_mower", "light", "media_player", "number", "remote",
    "select", "siren", "switch", "text", "vacuum", "water_heater",
}
# Data flags that send a call past its targets, which Phoenix resolved and judged. A broadcast
# addresses every node of the network. Read from every core services.yaml.
REACH_WIDENING_FLAGS = MappingProxyType({"zwave_js/multicast_set_value": ("broadcast",)})
# A caller's data that HA hands to the script or automation a call runs, which can read any
# variable whether or not a field declares it. A script run by name takes its data this way.
SCRIPT_INPUT_SERVICES = frozenset({"automation/trigger", "script/turn_on"})
SCRIPT_INPUT_FIELD = "variables"
# Media sources whose identifier is an entity ID: Home Assistant reads that camera or image
# for a media-source ID in any field of any service, checking only a context user's access.
MEDIA_SOURCE_ENTITY_DOMAINS = frozenset({"camera", "image"})
# Media sources that serve camera recordings and events under device, entry or console IDs no
# entity names, each named by its integration's domain. An ID from one can reach any camera that
# integration manages, so it needs the picture read of every camera entity the integration has.
MEDIA_SOURCE_RECORDING_DOMAINS = frozenset({"motioneye", "nest", "netatmo", "reolink", "unifiprotect"})
# Media sources whose items are shared media, open to any key: local media, internet radio,
# generated speech and media servers. Every other source can hold private photos, files and
# captures that no entity scopes (google_photos, immich, a custom integration's), so an ID from
# one needs cap_camera_read, as a sender such as smtp or ntfy would hand the item to anyone.
# ai_task serves generated images, which the key that generated one may still name without it.
MEDIA_SOURCE_OPEN_DOMAINS = frozenset({"dlna_dms", "jellyfin", "media_source", "radio_browser", "tts"})
# Items one media browse or search answer lists; Radio Browser lists a whole country at once.
MEDIA_LISTING_ITEMS_MAX = 300
# AI Task hands each attachment to the model, which describes it to the caller. Only an
# entity source can be scoped, so an attachment from any other source is refused, except an
# image the same key generated: every caller's images share one folder under guessable names.
AI_TASK_ATTACHMENT_FIELD = "attachments"
AI_TASK_IMAGE_SERVICE = "ai_task/generate_image"
# Generated images remembered per key, newest kept; memory only, so a restart forgets them.
AI_TASK_GENERATED_IMAGES_KEPT = 50
# Services that take an entity and cannot actuate it, or do nothing on physical and notify
# domains, so such a target adds no capability. A deliberate list: an unknown service on a
# lock stays gated, and readers that return door codes (schlage.get_codes,
# zwave_js.get_lock_usercode) stay out of it. homeassistant.turn_on and turn_off call the
# target domain's own turn_on or turn_off, which none of these domains has; toggle is not
# here because cover and valve have one. recorder.purge_entities keeps cap_registry_write.
NON_ACTUATING_SERVICES = frozenset({
    "homeassistant/turn_off",
    "homeassistant/turn_on",
    "homeassistant/update_entity",
    "homekit/reset_accessory",
    "logbook/log",
    "recorder/purge_entities",
    "zwave_js/ping",
    "zwave_js/refresh_notifications",
    "zwave_js/refresh_value",
})

# The keys HA's TargetSelection reads out of a service call's data. Each must be stripped
# from caller data, as HA unions a leftover selector with Phoenix's explicit entity list,
# reaching entities the permission tree, the gates and the guardrails never saw.
#
# Not in this set:
#  - "target": a target block only at HA's WS/REST boundary, and a real data field for
#    notify. unsupported_secondary_targets refuses the mapping form.
#  - "config_entry_id": TargetSelection does not read it.
#
# "exclude" only narrows, but after Phoenix resolved targets, so a call would reach fewer
# entities than were reviewed; list the wanted entities instead.
#
# Must match HA's cv.TARGET_SERVICE_FIELDS on every release, or a new selector widens reach.
TARGET_SELECTOR_KEYS = frozenset({"entity_id", "device_id", "area_id", "floor_id", "label_id", "exclude"})

# Server-owned exact control bindings, persisted with approval executor arguments.
APPROVAL_TARGETS_KEY = "_phoenix_approval_targets"
# Server-owned area and floor of the device a request names, persisted with a native tool's
# arguments so an approved call settles duplicate names as the reviewed one did.
INTENT_PREFERENCE_KEY = "_phoenix_preferred_area"
# Server-owned hash of the content an edit's review showed, persisted with its arguments; an
# approved edit whose target no longer hashes to it is refused.
APPROVAL_REVIEWED_HASH_KEY = "_phoenix_reviewed_hash"
APPROVAL_TARGETS_VERSION = 1
APPROVAL_TARGET_LIMIT = 1024
APPROVAL_TARGET_DEPTH = 16
APPROVAL_TARGET_ID_CHARS = 255

# Service fields whose selectors name additional HA entities, devices, or areas
# outside the service's ordinary target block. Home Assistant integrations use
# these for destinations, group members, source players, rooms, and similar
# secondary targets. Phoenix cannot authorize them by flattening the primary
# target, so call_service refuses them until a dedicated adapter models the
# field's exact authorization semantics. The runtime also discovers selector
# fields from HA's service descriptions; this set is the fail-closed fallback
# when a description cannot be loaded and an upgrade guard for newly added keys.
SECONDARY_TARGET_SELECTOR_KEYS = frozenset({
    "add_entities",
    "account",
    "bridge",
    "cleaning_area_id",
    "config_entry",
    "config_entry_id",
    "container_device_id",
    "device_ids",
    "doorbells",
    "domains",
    "entities",
    "entity",
    "entity_globs",
    "entry",
    "entry_id",
    "group_members",
    "master",
    "media_player",
    "media_player_entity_id",
    "pot",
    "remove_entities",
    "rooms",
    "slaves",
    "snapshot_entities",
    "source_player",
    "target_device",
    "tts_entity_id",
    "transfer_id",
    "vehicle",
})

# Service-name hints for core actuator domains whose real verbs differ from the naive guess
# (valve.open_valve, cover.open_cover). On ServiceNotFound, Phoenix returns an
# invalid_request naming these rather than the generic "Forbidden.".
#
# Leak safety: read only inside that post-authorization catch, after the cap gate, WRITE
# scope and the guardrails. The values are hardcoded public core names, never a live lookup, so a hint
# reveals nothing about custom services or unreachable domains. Absent domains keep
# "Forbidden.". Re-verify names on HA upgrades; obvious turn_on/turn_off domains are
# omitted.
DOMAIN_SERVICE_HINTS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "valve": ("open_valve", "close_valve", "stop_valve", "set_valve_position"),
    "cover": (
        "open_cover", "close_cover", "stop_cover", "set_cover_position",
        "open_cover_tilt", "close_cover_tilt", "set_cover_tilt_position",
    ),
    "lock": ("lock", "unlock", "open"),
    "climate": (
        "set_temperature", "set_hvac_mode", "set_fan_mode", "set_preset_mode",
        "set_humidity", "set_swing_mode", "turn_on", "turn_off",
    ),
    "fan": (
        "turn_on", "turn_off", "set_percentage", "set_preset_mode",
        "oscillate", "set_direction", "increase_speed", "decrease_speed",
    ),
    "vacuum": (
        "start", "stop", "pause", "return_to_base", "clean_spot",
        "locate", "set_fan_speed", "send_command",
    ),
    "humidifier": ("turn_on", "turn_off", "set_humidity", "set_mode"),
    "water_heater": (
        "set_temperature", "set_operation_mode", "set_away_mode",
        "turn_on", "turn_off",
    ),
    "media_player": (
        "turn_on", "turn_off", "media_play", "media_pause", "media_stop",
        "media_next_track", "media_previous_track", "volume_set", "volume_mute",
        "select_source", "play_media",
    ),
    "alarm_control_panel": (
        "alarm_arm_away", "alarm_arm_home", "alarm_arm_night",
        "alarm_arm_vacation", "alarm_disarm", "alarm_trigger",
    ),
    "lawn_mower": ("start_mowing", "pause", "dock"),
})

# AssistSatelliteEntityFeature.ANNOUNCE, mirrored like the vacuum bits below. Bit 2 is
# START_CONVERSATION, which does not imply announcements.
ANNOUNCE_BIT = 1

# vacuum feature bits (VacuumEntityFeature), mirrored rather than imported so nothing
# here pulls a component module into the import graph. HA's own vacuum intents set
# required_features, so an entity that cannot perform the operation is never targeted
# rather than being asked and erroring, and the native tools mirror that.
# HA-VERSION-SENSITIVE: a renumbered bit would silently target the wrong vacuums.
VACUUM_START_BIT = 8192
VACUUM_RETURN_HOME_BIT = 16
VACUUM_CLEAN_AREA_BIT = 16384

# Maximum number of log buckets returned by the MCP diagnostics tools.
MAX_LOG_ENTRIES = 100

# System-log preview/detail budgets use ASCII-escaped JSON byte accounting.
SYSTEM_LOG_MAX_MESSAGE_BYTES = 2048
SYSTEM_LOG_MAX_EXCEPTION_BYTES = 4096
SYSTEM_LOG_MAX_METADATA_BYTES = 512
SYSTEM_LOG_MAX_MESSAGE_VARIANTS = 5
SYSTEM_LOG_MAX_DETAIL_BYTES = 8192
SYSTEM_LOG_MAX_ENTRY_BYTES = 24 * 1024
SYSTEM_LOG_MAX_RESPONSE_BYTES = 32 * 1024

# Fixed crash-diagnostic source and independent input/output budgets.
FAULT_LOG_FILENAME = "home-assistant.log.fault"
FAULT_LOG_MAX_BYTES = 512 * 1024
FAULT_LOG_MAX_LINES = 2000
FAULT_LOG_MAX_BLOCK_BYTES = 32 * 1024
FAULT_LOG_MAX_PAGE_BYTES = 64 * 1024
FAULT_LOG_DEFAULT_LIMIT = 10
FAULT_LOG_MAX_CURSOR_LEN = 1024

# Logbook query bounds. Search is post-retrieval and never widens these windows.
MAX_LOGBOOK_RESOURCE_IDS = 100
MAX_LOGBOOK_HOME_DAYS = 7
MAX_LOGBOOK_NARROWED_DAYS = 31

# Levels get_logs and get_phoenix_diagnostics accept as `level`. INFO must stay absent: HA's
# system_log handler is fixed at WARNING, so offering it would promise records the store
# never keeps, and a quiet result would read as "nothing was logged". Distinct from
# log_read._LOG_LEVEL_RANK, which ranks a record's level.
#
# When to read get_capability_summary, said the same way on every surface that steers it, so
# models do not spend a call on it before every read.
ORIENTATION_GUIDANCE = (
    "Call get_capability_summary before a write or after a permission refusal; "
    "a question that only reads needs no orientation call."
)

LOG_LEVELS = ("WARNING", "ERROR")
LOG_LEVEL_ERROR_MESSAGE = (
    "level must be WARNING or ERROR. Home Assistant's system log holds WARNING "
    "and above only, so INFO and DEBUG entries never enter it and cannot be read "
    "through this tool. They are written to home-assistant.log on the server."
)
# get_logs can read them from its other source, so it says how instead.
GET_LOGS_LEVEL_ERROR_MESSAGE = (
    "level must be WARNING or ERROR. Home Assistant's system log holds WARNING "
    "and above only. To read an integration's INFO or DEBUG records, raise its "
    "level with set_integration_log_level, then call get_logs with source "
    "integration_debug and that integration."
)

# Cap on a tools/call request's "name" field before it is used for dispatch or
# logged as the audit method/resource. Every real tool name is well under this;
# it exists only to bound a malformed client (a local model emitting garbled
# tool-call syntax, e.g. stray XML-like tag debris or special tokens leaking
# into what should be a bare tool name) so the audit log cannot be bloated or
# made unreadable by an unbounded client-supplied string.
MAX_TOOL_NAME_LENGTH = 200

# Bounds on the alias set set_entity may write to an entity registry entry.
# Home Assistant does not bound them itself and the registry is persisted to
# .storage, so an agent sending a large list would bloat a file every restart
# reads. A real entity carries a handful of spoken names; these only ever clip
# something pathological. The length matches what a person would plausibly say
# to a voice assistant rather than any HA limit.
MAX_ENTITY_ALIASES = 32
MAX_ENTITY_ALIAS_LENGTH = 255
# The largest display precision set_entity writes to a sensor: the choices Home
# Assistant's entity settings dialog offers, so the dialog can still show what an
# agent set. Core leaves the value unbounded, and the frontend's number formatting
# throws on very large ones.
SENSOR_DISPLAY_PRECISION_MAX = 6
# How many entities one set_entity call with entity_ids may change. Each entity is
# checked at the call and again when it applies, and the approval runs inline in
# the administrator's request, so the bound keeps one batch to seconds. It is the
# preview bound, so an approval preview lists every entity it covers.
SET_ENTITY_MAX_BATCH = MAX_PREVIEW_ENTITY_IDS
# How many registry entries one delete_entity call with entity_ids may remove, for the same reasons.
DELETE_ENTITY_MAX_BATCH = MAX_PREVIEW_ENTITY_IDS
# How many devices one set_device call with devices may change, each with its own change. Every device
# meets a guardrail decision over all its entities at the call and again when it applies, so the bound is lower.
SET_DEVICE_MAX_BATCH = 100

# get_relationships: how many source paths one holder of a dangling reference
# reports before the rest become a count. A single deleted script can be called
# from many sub-buttons on one dashboard, and repeating that dashboard's identity
# for each spends most of the response on nothing an operator needs. The true
# total is always reported alongside, per the truncation contract, so a clipped
# list is never mistaken for a complete one.
MAX_DANGLING_PATHS = 3

# compare_entities: how many members of a list-valued attribute are named per
# side before the rest become a count. A light's effect_list and a media
# player's source_list run to hundreds of entries, and echoing both sides in
# full answers nothing the added/removed pair does not. The true totals are
# reported alongside, per the truncation contract.
MAX_COMPARE_LIST_VALUES = 25

# compare_entities: how many characters of one string attribute value are
# shown. This bounds ONE value's length rather than a page of rows, so nothing
# a caller could have asked for separately is withheld.
MAX_COMPARE_VALUE_CHARS = 200

# wait_for_approval, PLURAL form only: how many characters of one approval's
# tool result are echoed. A batch is a list of STATUSES, not a list of results.
# Twelve approved `edit_automation` records each echo their whole config, which
# can exceed a caller's output limit, so the answer to "did my twelve writes
# land" could not be delivered at all. An ERROR's text is the
# part that has to survive, and it is short: an agent told only "rejected",
# with the executor's reason buried, retries the same doomed call. A success
# only needs to say it succeeded. The single-id form stays unbounded and is
# where a full result is read.
MAX_APPROVAL_RESULT_CHARS = 500

# Hard cap for the search_entities free-text query. Ranking tokenizes on
# whitespace and the fuzzy fallback runs difflib against every accessible
# entity, so an unbounded query could stall the event loop; a real query is far
# shorter than this.
MAX_SEARCH_QUERY_LEN = 512
# The radio types search_entities can filter by, each recognized from the device
# registry rather than inferred from names: zigbee (ZHA or Zigbee2MQTT), zwave
# (Z-Wave JS), matter (Matter over Thread or Wi-Fi) and bluetooth (devices
# reached by a Bluetooth address).
SEARCH_RADIO_TYPES = ("zigbee", "zwave", "matter", "bluetooth")
# Home Assistant records a battery reading but no mains or other power source.
SEARCH_POWER_TYPES = ("battery",)
# Bound opt-in membership normalization and disclosure across one search page.
MAX_SEARCH_MEMBERS = 256
MAX_SEARCH_MEMBER_CHECKS = 4096
MAX_SEARCH_MEMBER_ID_LEN = 255

# Hard cap (and default) for the bounded watch_entity tool.
# It blocks the tool call up to this many seconds waiting for a state change.
MAX_SUBSCRIPTION_SECONDS = 30

# test_trigger and test_condition: the classic trigger and condition types whose reach a key's
# scope can prove. Each reads only the entities, zones and templates it names, or for a device
# trigger or condition every entity of its device. Core's new entity triggers and conditions
# are admitted by their base class instead, their targets expanded as Core expands them.
# Everything else is refused: an event, MQTT or webhook trigger has no entity scope, and a
# conversation trigger registers sentences.
AUTOMATION_TEST_TRIGGERS = frozenset({
    "device", "homeassistant", "numeric_state", "state", "sun", "template", "time", "time_pattern", "zone",
})
AUTOMATION_TEST_CONDITIONS = frozenset({
    "and", "device", "not", "numeric_state", "or", "state", "sun", "template", "time", "zone",
})
AUTOMATION_TEST_UNSCOPED_KEYS = frozenset({"area_id", "device_id", "floor_id", "label_id"})
# Triggers one test_trigger call may register at once.
AUTOMATION_TEST_MAX_TRIGGERS = 10

# How often the MCP endpoint writes to an SSE-framed response while the request
# is still being handled. A confirm gate can hold a response for up to
# MAX_CONFIRM_INLINE_WAIT_SECONDS with nothing on the wire, which is exactly the
# shape a reverse proxy drops; a frame every 15s keeps the connection alive and,
# when the client supplied a progressToken, tells it what the hold is waiting for.
MCP_SSE_KEEPALIVE_SECONDS = 15.0

# The MCP protocol revisions this transport implements, newest first. Phoenix
# is deliberately dual-era: modern requests use 2026-07-28 per-request metadata,
# while initialize selects the older 2025-03-26 session lifecycle. Response
# fields are shaped for the selected era, since modern-only fields can break
# strict legacy clients.
#
# ADDING AN ENTRY IS A COMPLIANCE CLAIM, NOT A LABEL. Do not add an intermediate
# legacy revision unless every MUST introduced by that revision is implemented.
MCP_PROTOCOL_VERSIONS: tuple[str, ...] = ("2026-07-28", "2025-03-26")
MCP_AUTHORITY_CHANGED_ERROR = 1001
MCP_LEGACY_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-03-26",)
MCP_LEGACY_PROTOCOL_VERSION_PREFERRED = MCP_LEGACY_PROTOCOL_VERSIONS[0]

# Freshness hint (milliseconds) on the server/discover result. Nothing in it is
# enforcement: identity and the version list are fixed for a build, and the
# instructions are advisory prose that every cap gate re-derives on the call
# itself, so a client holding a stale copy can be wrong about what to SAY and
# never about what it is allowed to DO.
MCP_DISCOVER_TTL_MS = 300_000

# Freshness hint (milliseconds) on skills/list, skills/get and the skill's
# resources/read. The skill text is fixed for a build, and a Phoenix update
# restarts Home Assistant, so an hour only delays a client seeing a new guide.
MCP_SKILL_TTL_MS = 3_600_000

# Where an MCP client names the device it speaks for, as Core's MCP server reads them: the
# header on any request, overridden by the request metadata key when that is present. A device
# ID longer than this, or with other characters than Core's IDs use, reads as no device.
MCP_DEVICE_ID_HEADER = "Home-Assistant-Device-Id"
MCP_DEVICE_ID_META = "io.home-assistant/device_id"
MCP_DEVICE_ID_MAX_CHARS = 64

# The panel's static folder, served by Home Assistant without authentication. It holds the
# panel bundles and Phoenix's icon, which MCP clients may show beside the server's name.
FRONTEND_URL_PATH = "/local/phoenix-mcp"
# Each icon as (file, size); the sizes match the PNGs.
MCP_SERVER_ICONS: tuple[tuple[str, str], ...] = (("icon.png", "256x256"), ("icon@2x.png", "512x512"))

# An access key's inline wait on a confirm gate, in seconds, before the pending_approval
# reply. 0 means off and is the default; the maximum stays within typical MCP client
# timeouts.
#
# Off by default because only the agent knows whether it needs the outcome now. Holding
# blocks a request, so approval N+1 cannot be created until approval N stops waiting: at 60
# seconds, twenty writes take twenty minutes to reach the queue. Agents call
# wait_for_approval, with several ids, when they want outcomes; the wait stays opt-in.
MIN_CONFIRM_INLINE_WAIT_SECONDS = 30
MAX_CONFIRM_INLINE_WAIT_SECONDS = 180
DEFAULT_CONFIRM_INLINE_WAIT_SECONDS = 0

# search_entities similarity cutoff (difflib ratio, 0.0-1.0) for the typo-tolerant
# fallback pass. Only consulted when exact token-AND matching returns nothing, so
# it never changes results for a query that already matches; a candidate must
# score at least this against the entity_id, object_id, or friendly_name to show.
SEARCH_FUZZY_MATCH_CUTOFF = 0.6

# Directories (relative to the HA config dir) the cap_filesystem tools may touch.
# Paths are realpath-resolved and must stay within one of these, blocking traversal.
FILESYSTEM_ALLOWED_DIRS = ("www", "themes", "custom_templates")
# Maximum file size (bytes) the file and YAML read tools will return inline.
MAX_FILE_BYTES = 1_048_576
YAML_MAX_DEPTH = 64
YAML_MAX_EXPANDED_NODES = 100_000

# Targeted public-input diagnostics; unrelated extra arguments stay tolerated.
UNKNOWN_ARGUMENT_PROTECTED_FIELDS = MappingProxyType({
    "get_dashboard_config": (
        "url_path", "query", "entity_id", "card_type", "heading", "view", "path", "all_dashboards"),
    "set_dashboard_config": ("url_path", "expected_hash"),
    "add_dashboard_card": ("url_path", "view_index", "section_index", "position", "expected_hash"),
    "edit_dashboard_card": ("url_path", "view_index", "section_index", "card_index", "expected_hash"),
    "delete_dashboard_card": ("url_path", "view_index", "section_index", "card_index", "expected_hash"),
    "patch_dashboard": ("target", "changes", "expected_hash"),
    "edit_dashboard": ("dashboard_id",),
    "delete_dashboard": ("dashboard_id",),
    "list_files": ("path",),
    "read_file": ("path",),
    "get_yaml_config": ("file", "key"),
    "set_entity": ("entity_id", "entity_ids"),
    "delete_entity": ("entity_id", "entity_ids"),
    "set_device": ("device_id", "devices"),
    "remove_device": ("device_id", "config_entry_id"),
    "set_integration": ("entry_id",),
    "call_service": ("service", "targets"),
    "dry_run_service": ("service", "targets"),
    "repair_statistic": ("statistic_id", "operation"),
})
UNKNOWN_ARGUMENT_ALIASES = MappingProxyType({
    "url_path": ("dashboard_url", "dashboard_url_path", "dashboard_path", "dashboard", "dashboard_id", "url"),
    "dashboard_id": ("dashboard", "dashboard_url", "url_path"),
    "file": ("filename", "file_name", "file_path", "path"),
    "path": ("filename", "file_name", "file_path", "directory"),
    "targets": ("target", "entity_ids", "device_ids", "area_ids", "entities"),
    "entity_id": ("entity", "entity_ids", "entities", "statistic_id"),
    "device_id": ("device", "device_ids"),
    "entry_id": ("integration_id", "config_entry_id"),
    "start_time": ("start",),
    "end_time": ("end",),
    "statistic_types": ("types", "statistic_type", "stat_types"),
    "device_class": ("device_classes",),
    "query": ("name",),
})
UNKNOWN_ARGUMENT_MAX_NAME = 80
UNKNOWN_ARGUMENT_MAX_ERRORS = 8

# Value-free authoring error projection budgets.
AUTHORING_MAX_ERRORS = 8
AUTHORING_MAX_PATH_DEPTH = 8
# Authoring warnings look up at most this many entity targets per config.
AUTHORING_TARGET_CHECK_MAX = 100
# A template trigger or condition longer than this is never matched against a native form.
AUTHORING_NATIVE_TEMPLATE_MAX = 500
# Trace scoping replaces anything nested deeper than this with a sentinel.
TRACE_SCOPE_MAX_DEPTH = 32
# Longest HA field help (data_description or label) attached to a helper flow field.
HELPER_FIELD_HELP_MAX = 300
# Longest HA step description attached to a helper flow form.
HELPER_STEP_HELP_MAX = 600
# Most select options of one flow field that get the integration's own label.
FLOW_OPTION_LABELS_MAX = 100
# How long one repair fix or subentry flow waits in all on steps Home Assistant runs by
# itself (a migration, a firmware or restart step) before it reports the step still running.
FLOW_PROGRESS_WAIT_SECONDS = 120

# The delegated persona has a bounded household catalog, narrowed by capabilities.
HOME_COMPANION_TOOLS = frozenset({
    "get_capability_summary", "search_entities", "describe_entity", "describe_area",
    "get_state", "get_history", "get_statistics", "compare_states",
    "compare_entities", "get_calendar_events", "get_overview", "get_relationships",
    "recent_activity", "list_areas", "list_floors", "list_devices", "get_device",
    "homeassistant__GetLiveContext", "llm__GetDateTime", "intent__HassTurnOn", "intent__HassTurnOff",
    "light__HassLightSet", "fan__HassFanSetSpeed", "climate__HassClimateSetTemperature",
    "intent__HassSetPosition", "media_player__HassSetVolume", "media_player__HassSetVolumeRelative",
    "media_player__HassMediaPause", "media_player__HassMediaUnpause", "media_player__HassMediaNext",
    "media_player__HassMediaPrevious", "media_player__HassMediaSearchAndPlay",
    "media_player__HassMediaPlayerMute", "media_player__HassMediaPlayerUnmute",
    "intent__HassCancelAllTimers", "vacuum__HassVacuumStart", "vacuum__HassVacuumReturnToBase",
    "vacuum__HassVacuumCleanArea", "intent__HassStopMoving",
})
HOME_COMPANION_CONTROL_TOOLS = frozenset({
    name for name in HOME_COMPANION_TOOLS if "__Hass" in name
})
HOME_COMPANION_CONTROL_DOMAINS = frozenset({
    "light", "fan", "switch", "input_boolean", "climate", "cover", "valve",
    "media_player", "vacuum", "humidifier", "timer",
})
# Reads whose states can answer on their own; any other read leaves the answer to the model.
HOME_COMPANION_STATE_READ_TOOLS = frozenset({"search_entities", "get_state", "get_capability_summary"})
HOME_COMPANION_READ_DOMAINS = frozenset({"sensor", "binary_sensor", "weather", "calendar", "sun"})
HOME_COMPANION_TOOL_DOMAINS = MappingProxyType({
    "light__HassLightSet": ("light",), "fan__HassFanSetSpeed": ("fan",),
    "climate__HassClimateSetTemperature": ("climate",),
    "intent__HassSetPosition": ("cover", "valve"), "intent__HassStopMoving": ("cover",),
    "intent__HassCancelAllTimers": ("timer",),
    **{name: ("media_player",) for name in HOME_COMPANION_CONTROL_TOOLS if name.startswith("media_player__")},
    **{name: ("vacuum",) for name in HOME_COMPANION_CONTROL_TOOLS if name.startswith("vacuum__")},
})
HOME_COMPANION_MAX_FORMAT_CORRECTIONS = 1
HOME_COMPANION_FORMAT_ERROR_CODES = frozenset({'provider_malformed', 'bad_tool_call'})
HOME_COMPANION_GROUP_WORDS = frozenset({
    "switches", "thermostats", "covers", "blinds", "shades", "valves", "speakers", "players", "vacuums",
    "humidifiers", "timers", "heaters",
    "all", "both", "every", "lights", "fans", "alle", "beide", "lichter", "lampen", "ventilatoren",
    "todos", "todas", "ambas", "ambos", "luces", "ventiladores", "tous", "toutes", "lumières", "lampes",
    "ventilateurs", "tutti", "tutte", "luci", "ventilatori", "allemaal", "lichten",
    "wszystkie", "oba", "obie", "światła", "wentylatory", "все", "оба", "обе", "светильники", "вентиляторы",
    "alla", "båda", "samtliga", "lampor", "lamporna", "fläktar", "fläktarna",
    "samtlige", "begge", "lamper", "lamperne", "ventilatorer", "ventilatorerne",
    "lampene", "lysene", "vifter", "viftene",
    "kaikki", "kaikkia", "molemmat", "valot", "valoja", "lamput", "tuulettimet",
    # The other devices Home Companion operates, in the plural each language uses for a command.
    "lamps", "bulbs", "curtains", "drapes", "shutters", "awnings", "plugs", "outlets", "sockets", "televisions", "tvs",
    "radiators", "doors", "gates", "devices", "appliances",
    "rollläden", "rolläden", "rollos", "jalousien", "vorhänge", "gardinen", "markisen", "steckdosen", "thermostate",
    "ventile", "heizungen", "geräte", "tore", "garagentore",
    "persianas", "cortinas", "estores", "toldos", "interruptores", "enchufes", "altavoces", "termostatos", "válvulas",
    "lámparas", "bombillas", "televisores", "radiadores", "puertas",
    "volets", "stores", "rideaux", "interrupteurs", "prises", "enceintes", "parleurs", "vannes", "ampoules",
    "radiateurs", "téléviseurs", "télés", "portes",
    "tapparelle", "persiane", "tende", "serrande", "veneziane", "interruttori", "prese", "altoparlanti", "casse",
    "termostati", "valvole", "lampade", "lampadine", "termosifoni", "televisori",
    "gordijnen", "rolluiken", "jaloezieën", "rolgordijnen", "zonweringen", "schakelaars", "stopcontacten",
    "luidsprekers", "thermostaten", "kleppen", "verwarmingen", "radiatoren", "apparaten", "deuren",
    "rolety", "żaluzje", "zasłony", "markizy", "bramy", "przełączniki", "wyłączniki", "gniazdka", "głośniki",
    "termostaty", "zawory", "lampy", "żarówki", "grzejniki", "telewizory", "urządzenia", "wszystkich",
    "шторы", "жалюзи", "рольставни", "занавески", "выключатели", "розетки", "колонки", "динамики", "термостаты",
    "клапаны", "лампы", "лампочки", "батареи", "обогреватели", "телевизоры", "устройства", "всех", "всё",
    "persienner", "persiennerna", "gardiner", "gardinerna", "rullgardiner", "rullgardinerna", "markiser", "markiserna",
    "strömbrytarna", "brytarna", "uttagen", "högtalarna", "termostater", "termostaterna", "ventiler", "ventilerna",
    "elementen", "lysena", "enheterna",
    "persiennerne", "gardinerne", "rullegardiner", "rullegardinerne", "markiserne", "kontakter", "kontakterne",
    "stikkontakter", "stikkontakterne", "højttalere", "højttalerne", "termostaterne", "ventilerne", "radiatorer",
    "radiatorerne", "enhederne",
    "persiennene", "gardinene", "rullegardinene", "markisene", "brytere", "bryterne", "stikkontaktene", "høyttalere",
    "høyttalerne", "termostatene", "ventilene", "ovner", "ovnene", "enhetene",
    "verhot", "verhoja", "kaihtimet", "kaihtimia", "sälekaihtimet", "rullaverhot", "markiisit", "kytkimet", "kytkimiä",
    "pistorasiat", "pistorasioita", "kaiuttimet", "kaiuttimia", "termostaatit", "venttiilit", "patterit", "lamppuja",
    "tuulettimia", "laitteet",
    # Korean "all", "whole" and "both" stand as words of their own; inside another word they mean nothing.
    "모두", "다", "전체", "양쪽",
})
# Chinese, Japanese and Korean write these without a space before the next word.
HOME_COMPANION_GROUP_PHRASES = (
    "所有", "全部", "すべて", "全て", "모든", "전부",
    "都关", "都關", "都打开", "都打開", "都开", "都開", "都调", "都調", "都拉", "都停", "都设", "都設",
    "全关", "全關", "全开", "全開", "两个灯", "兩個燈", "两盏", "兩盞", "每个", "每個", "每盏", "每盞",
    "ぜんぶ", "両方",
    "조명들", "전등들", "램프들", "커튼들", "블라인드들", "스위치들", "선풍기들", "스피커들", "기기들",
)
# Words above that are one device in a language the request declares: the Scandinavian "the lamp",
# "the curtain" and "the awning", and the Polish and Russian genitive of one device after what is set on it.
HOME_COMPANION_ONE_DEVICE_PATTERNS = MappingProxyType({
    'da': r'\b(?:lampen|gardinen|markisen)\b',
    'nb': r'\b(?:lampen|gardinen|markisen)\b',
    'sv': r'\b(?:gardinen|markisen)\b',
    'pl': r'\b(?:jasność|jasności|pozycję|pozycji|kolor|barwę|głośność|temperaturę|poziom|stan)'
          r'\s+(?:światła|lampy|rolety|zasłony|markizy|bramy)\b',
    'ru': r'\b(?:яркость|яркости|положение|позицию|цвет|громкость|температуру|уровень|состояние)'
          r'\s+(?:лампы|лампочки|шторы|занавески|розетки|колонки|батареи)\b',
})
HOME_COMPANION_CONTEXT_PATTERNS = MappingProxyType({
    'en': r'\b(those|these|them|it|that|this|same|previous)\b',
    # A singular "this" before a time, a room or what is playing ("cette nuit", "questa canzone") is no device.
    'de': r'\b(diese|dieses(?!\s+(?:zimmer|haus|stockwerk|lied|album|mal))|diesen|jene|jenes|jenen|das|es|ihn|vorherigen)\b',
    'es': r'\b(esas|esos|esa|ese|estas|estos|est[ae](?!\s+(?:noche|tarde|mañana|semana|fin|vez|habitación|cuarto|sala|salón|casa'
          r'|zona|planta|piso|canción|pista|tema|música|lista))|aquellas|aquellos|aquella|aquel|eso|esto|anteriores)\b',
    'fr': r'\b(ces|cet(?!\s+(?:après|étage|album|appartement|endroit))|cette(?!\s+(?:nuit|semaine|fois|année|pièce|chambre|salle'
          r'|maison|zone|chanson|piste|musique|liste))|ce(?=\s+(?:volet|store|rideau|ventilateur|thermostat|radiateur|chauffage|truc))'
          r'|ceux|celles|cel(?:le|ui)-(?:ci|là)|ça|cela|précédents)\b',
    'it': r'\b(queste|questi|questa(?!\s+(?:sera|notte|mattina|settimana|volta|stanza|camera|casa|zona|canzone|traccia|musica))'
          r'|quelle|quelli|quella|quel|quei|quegli|questo|quello|precedenti)\b',
    'nl': r'\b(die|deze|dat|dit|vorige)\b',
    'pl': r'\b(te|tamte|tamten|tamta|tamtą|to|ją|poprzednie)\b',
    'sv': r'\b(dessa|detta|denna|dem|den|det|de|samma|föregående|förra)\b',
    'da': r'\b(disse|dette|denne|dem|den|det|de|samme|forrige|tidligere)\b',
    'nb': r'\b(disse|dette|denne|dem|den|det|de|samme|forrige|tidligere)\b',
    'fi': r'\b(nämä|näitä|nuo|noita|ne|niitä|tämä|tätä|tuo|tuota|se|sitä|sama|samat|edellinen|edelliset|aiemmat)\b',
    'ru': r'\b(эти|те|их|это|тот|та|его|её|ее|этот(?!\s+(?:раз|этаж|трек))|эту(?!\s+(?:ночь|неделю|комнату|зону|песню))'
          r'|предыдущие)\b',
    # Simplified and Traditional. A lone 它 is "it"; 其它 means "other".
    'zh': r'那些|这些|這些|那个|那個|这个|這個|之前|(?<!其)它',
    # これから is "from now on", それから "and then", あれば "if there is".
    'ja': r'それら|あれら|それ(?!から|では|じゃ|ぞれ)|あれ(?!ば)|これ(?!から)|前の',
    # The spoken 이거 also ends other words: 줄이거나 is "lower or".
    'ko': r'그것|이것|저것|(?<!\w)(?:그거|이거|저거|그걸|이걸|저걸|그게|이게|저게)|(?<!\w)그(?=\s+(?!다음|후|외|때|전))|이전',
})
# "It" joined to its verb, or told from an article only by the verb beside it, in the words people use
# for a device ("apágala", "éteins-la", "spegnila", "zet hem uit", "wyłącz go"). Read in every request.
HOME_COMPANION_PRONOUN_PATTERNS = MappingProxyType({
    'es': r'\b(?:p[oó]n|det[eé]n)l[oa]s?\b'
          r'|\b(?:ap[aá]g|enci[eé]nd|encend|pr[eé]nd|s[uú]b|b[aá]j|ci[eé]rr|cerr|[aá]br|d[eé]j|p[oó]ng?|p[aá]r|det[eé]n|act[ií]v'
          r'|desact[ií]v|aj[uú]st|aum[eé]nt|red[uú]c|at[eé]n[uú]|p[aá]us|sil[eé]nci|c[aá]mbi|con[eé]ct|descon[eé]ct)u?'
          r'(?:[aáeéií]|[ae]n|[aá]d|[eé]d|[aá]r|[eé]r|[ií]r|[aá]ndo|i[eé]ndo)(?:me|nos|se)?l[oa]s?\b'
          r'|(?<!-)\bme\s+l[oa]s?\b|\bl[oa]s?\s+(?:puedes|podr[ií]as)\b',
    'fr': r'(?<=\w)[-\u2010\u2011](?:la|le|les)\b(?!-(?!moi\b))'
          r"|\b(?:l['\u2019]|(?:la|le|les)\s+)(?:éteindre|allumer|rallumer|fermer|ouvrir|baisser|monter|remonter|mettre"
          r'|remettre|régler|arrêter|couper|activer|désactiver|augmenter|diminuer|tamiser|relancer)\b'
          r'|\b(?:éteins|allume|rallume|ferme|ouvre|baisse|monte|arrête|coupe|éteignez|allumez|fermez|ouvrez)'
          r'\s+(?:la|le|les)(?=\s*(?:$|[.,;:!?]|maintenant\b|à\s*\d))',
    'it': r'\b(?!aprile\b)(?:spegn|accend|riaccend|alz|abbass|chiud|apr|mett|impost|ferm|attiv|disattiv|regol|aument|riduc|silenzi)'
          r'(?:a|i|[aei]te|ar|er|ir|iamo|[ae]ndo)(?:me|te|ce)?l[aeio]\b'
          r'|\bme\s+l[aeio]\b|\bl[aeio]\s+(?:puoi|potresti)\b',
    # Swedish "hem" is "home", so the Dutch one needs its own particle or verb.
    'nl': r'\bhem\s+(?:(?:even|nu|weer|maar|eens|alsjeblieft)\s+)?(?:uit|aan|op|neer|dicht|open|hoger|lager|harder|zachter'
          r'|warmer|kouder|feller|terug|uitzetten|aanzetten|uitdoen|aandoen|uitschakelen|inschakelen|dimmen|sluiten|openen)\b'
          r'|\b(?:dim|stop|sluit|open|pauzeer|activeer)\s+hem\b',
    'pl': r'\b(?:w(?:y)?łącz|przełącz|zgaś|zgas|zapal|zamkn|otw[oó]rz|otwier|ścisz|podgłośn|przyciemn|rozjaśn|ustaw|zatrzym'
          r'|podnieś|opuś|zmniejsz|zwięks|wstrzym|wznów)\w*\s+(?:go|je|ten|tę|tą)\b'
          r'|\b(?:go|je)\s+(?:proszę\s+)?(?:w(?:y)?łącz|przełącz|zgas|zapal|zamkn|otw[oó]rz|otwier|ścisz|ustaw|zatrzym)',
})
# Of those words, the ones another shipped language uses as an article, a preposition or a
# possessive ("set the lamp to 21", "apaga la luz de la cocina"). Outside the language the
# request declares they count only where a pronoun stands: at the end, or before one of the
# words below, as in "mach das aus". The articles count nowhere else, in their own language too.
HOME_COMPANION_ARTICLE_CONTEXT_WORDS = frozenset({"de", "den", "det", "dem", "das"})
HOME_COMPANION_SHARED_CONTEXT_WORDS = HOME_COMPANION_ARTICLE_CONTEXT_WORDS | frozenset({
    "to", "te", "es", "die", "dit", "se", "ne", "tuo", "quelle", "quel", "este", "esta",
})
HOME_COMPANION_AFTER_PRONOUN_WORDS = frozenset({
    "aus", "an", "ein", "ab", "auf", "zu", "hoch", "runter", "herunter", "heller", "dunkler", "lauter", "leiser",
    "wärmer", "kälter", "wieder", "bitte", "jetzt",
    "uit", "aan", "op", "neer", "dicht", "hoger", "lager", "harder", "zachter", "warmer", "kouder", "weer", "nu",
    "av", "på", "upp", "ner", "varmare", "kallare", "igen", "tack", "af", "til", "fra", "ned", "varmere", "koldere",
    "opp", "kaldere", "igjen", "nå", "takk", "där", "här", "der", "her", "pois", "päälle", "kiinni", "auki",
})
# Pronouns that are far more often an article or, in German, the formal "you" after a verb in -en
# ("schalten Sie das Licht aus"). They count in any request only where nothing but the words above
# and below stands between them and the end of the clause, or before the value they are set to:
# "mach sie bitte aus", "zet het zachter", "gör den ljusare", "stell sie auf 50 Prozent".
HOME_COMPANION_CLAUSE_PRONOUN_PATTERNS = (
    r'(?<!en\s)sie', r'(?<!aan\s)het', 'ze', 'den', 'det', 'dem', 'de', 'das', 'es',
)
HOME_COMPANION_CLAUSE_END_WORDS = HOME_COMPANION_AFTER_PRONOUN_WORDS | frozenset({
    "mal", "gleich", "sofort", "alle", "ausschalten", "einschalten", "anschalten", "abschalten", "ausmachen", "anmachen",
    "dimmen", "schliessen", "öffnen",
    "even", "maar", "eens", "allemaal", "alsjeblieft", "feller", "uitzetten", "aanzetten", "uitdoen", "aandoen",
    "uitschakelen", "inschakelen", "sluiten", "openen",
    "ljusare", "mörkare", "starkare", "svagare", "högre", "lägre", "tystare",
    "lysere", "mørkere", "kraftigere", "svagere", "svakere", "højere", "høyere", "lavere",
})
HOME_COMPANION_CLAUSE_CONJUNCTIONS = frozenset({"und", "oder", "en", "och", "og"})
HOME_COMPANION_VALUE_PREPOSITIONS = frozenset({"auf", "op", "på", "til"})
HOME_COMPANION_TYPO_MIN_LENGTH = 5
HOME_COMPANION_GENERIC_TARGET_WORDS = HOME_COMPANION_GROUP_WORDS | frozenset({
    "climate", "thermostat", "cover", "blind", "shade", "valve", "media", "player", "speaker", "vacuum",
    "humidifier", "timer", "heater", "input", "boolean", "temperature", "volume", "position", "set",
    "open", "close", "stop", "start", "pause", "play", "mute", "unmute", "cancel",
    "schalter", "thermostate", "thermostat", "rollladen", "rollläden", "ventil", "lautsprecher", "staubsauger",
    "interruptor", "interruptores", "termostato", "termostatos", "persiana", "persianas", "válvula", "altavoz",
    "interrupteur", "interrupteurs", "volet", "volets", "vanne", "aspirateur",
    "interruttore", "interruttori", "tapparella", "tapparelle", "valvola", "altoparlante", "aspirapolvere",
    "schakelaar", "schakelaars", "thermostaat", "jaloezie", "jaloezieën", "klep", "luidspreker", "stofzuiger",
    "przełącznik", "przełączniki", "termostat", "roleta", "rolety", "zawór", "głośnik", "odkurzacz",
    "выключатель", "выключатели", "термостат", "термостаты", "жалюзи", "клапан", "динамик", "пылесос",
    'light', 'lamp', 'lamps', 'fan', 'turn', 'switch', 'on', 'off', 'the', 'in', 'of', 'my',
    'licht', 'lampe', 'ein', 'aus', 'schalte', 'luz', 'enciende', 'apaga', 'las', 'los',
    'lumière', 'allume', 'éteins', 'les', 'la', 'luce', 'accendi', 'spegni', 'le', 'i',
    'zet', 'aan', 'uit', 'włącz', 'wyłącz', 'światło', 'включи', 'выключи', 'свет',
    'lampa', 'lampan', 'tänd', 'släck', 'fläkt', 'brytare', 'termostat', 'persienn', 'ventil', 'högtalare', 'dammsugare',
    'lampe', 'lampen', 'tænd', 'sluk', 'ventilator', 'kontakt', 'persienne', 'højttaler', 'støvsuger',
    'slå', 'skru', 'vifte', 'bryter', 'høyttaler',
    'valo', 'lamppu', 'sytytä', 'sammuta', 'tuuletin', 'kytkin', 'termostaatti', 'verho', 'venttiili', 'kaiutin', 'imuri',
    "leuchte", "rollo", "jalousie", "lámpara", "ventilador", "ventilateur", "enceinte", "store",
    "lampada", "ventilatore", "veneziana", "rolluik", "lampę", "wentylator", "roletę", "żaluzja", "żaluzję",
    "лампа", "лампу", "светильник", "вентилятор", "штора", "штору", "колонка", "колонку",
    "persiennen", "brytaren", "fläkten", "termostaten", "kontakten", "ventilatoren", "bryteren", "viften",
})
HOME_COMPANION_SENSOR_CLASSES = frozenset({
    "temperature", "humidity", "illuminance", "power", "energy", "battery",
})
HOME_COMPANION_REPORT_STATUSES = frozenset({"completed", "partial", "clarification_needed", "pending_approval", "refused"})
# Provider failure codes that mean its rate limit, which Voice and Home Companion name as such.
PROVIDER_RATE_LIMIT_CODES = frozenset({"rate_limit", "provider_rate_limit_exhausted"})
HOME_COMPANION_ACCEPTED_TEMPLATES = MappingProxyType({
    style: f"companion_accepted_{style}" for style in CONVERSATION_STYLES
})
HOME_COMPANION_POWER_TEMPLATES = MappingProxyType({"on": "companion_power_on", "off": "companion_power_off"})
HOME_COMPANION_ACTION_KIND_TEMPLATES = MappingProxyType({'light': 'companion_action_lights', 'fan': 'companion_action_fans', 'other': 'companion_action_devices'})
HOME_COMPANION_EXCEPTION_TEMPLATES = MappingProxyType({'unavailable': 'companion_unavailable_targets', 'unverified': 'companion_unverified_targets'})
HOME_COMPANION_COUNT_TEMPLATES = MappingProxyType({
    style: f"companion_count_{style}" for style in CONVERSATION_STYLES
})
HOME_COMPANION_COUNT_KIND_TEMPLATES = MappingProxyType({
    "light": "companion_kind_light", "fan": "companion_kind_fan",
    "sensor": "companion_kind_sensor", "other": "companion_kind_other",
})
# Plain spoken sentences a character style says in its own voice: style, then plain key,
# then the character's key. The serious ones (unavailable, unverified, refused, approvals)
# stay plain in every style.
HOME_COMPANION_CHARACTER_TEMPLATES = MappingProxyType({
    style: MappingProxyType({
        key: f"{key}_{style}" for key in (
            "companion_power_on", "companion_power_off", "companion_verified",
            "companion_count_groups", "companion_count_scope", "companion_readings",
        )
    })
    for style in ENGLISH_ONLY_CONVERSATION_STYLES
})
HOME_COMPANION_VERIFIED_TEMPLATES = MappingProxyType({
    "concise": "companion_verified_short", "balanced": "companion_verified", "detailed": "companion_verified",
})
HOME_COMPANION_CLIENT_IP = "home_companion"
HOME_COMPANION_MAX_ROUNDS = 4
HOME_COMPANION_MAX_CALLS = 8
HOME_COMPANION_MAX_REQUEST_BYTES = 4096
HOME_COMPANION_MAX_CATALOG_BYTES = 65536
HOME_COMPANION_MAX_REPORT_ENTITIES = 128
HOME_COMPANION_MAX_REPORT_NAMES = 8
HOME_COMPANION_TIMEOUT_SECONDS = 120

# Location registry admission and private approval bindings.
LOCATION_REGISTRY_COLLECTION_LIMIT = 100
LOCATION_REGISTRY_TEXT_LIMIT = 255
LOCATION_REGISTRY_BINDING = "_location_registry_binding"

# Private approval binding for set_dashboard_resource: the hash of the resource
# list as reviewed, so an approval cannot apply to a list that changed since.
DASHBOARD_RESOURCE_BINDING = "_dashboard_resource_binding"
# Statistics repairs. The binding is the reviewed statistic's state; Core runs each repair on its
# Recorder queue, so the executor waits this long for it before reading the result back.
STATISTIC_REPAIR_BINDING = "_statistic_repair_binding"
STATISTIC_REPAIR_RULE_FINGERPRINT = "_statistic_repair_rule_fingerprint"
STATISTIC_REPAIR_WAIT_SECONDS = 30
# The Recorder may still be running the repair when its queue looks empty: read back this long, this often.
STATISTIC_REPAIR_CONFIRM_SECONDS = 5.0
STATISTIC_REPAIR_CONFIRM_STEP_SECONDS = 0.1
# Resource types offered to agents. Home Assistant also accepts "html", whose
# HTML imports no current browser loads.
DASHBOARD_RESOURCE_TYPES = ("module", "css", "js")
DASHBOARD_RESOURCE_URL_MAX_LENGTH = 2048
# The static roots a resource may load from: www/ and the files HACS serves.
DASHBOARD_RESOURCE_LOCAL_PREFIXES = ("/local/", "/hacsfiles/")
DASHBOARD_RESOURCE_OWNERSHIP_STORAGE_KEY = "phoenix_mcp_dashboard_resources"
LOCATION_REGISTRY_FIELDS = frozenset({
    "name", "icon", "aliases", "floor_id", "level", "labels", "add_labels", "remove_labels",
})

# Bound public configuration-check summaries; raw validation prose stays in HA.
MAX_CONFIG_CHECK_MESSAGES = 50
# Installed apps get_system_health lists on a Supervisor installation; the rest are counted.
SYSTEM_HEALTH_MAX_APPS = 100

# Resolved approval history is bounded; unresolved effects retain their evidence.
APPROVAL_HISTORY_LIMIT = 500
APPROVAL_HISTORY_DAYS = 7
APPROVAL_PAYLOAD_RETENTION_SECONDS = 3600

# Optional administrator conversation history, independent of safety journals.
CONVERSATION_LOG_STORAGE_KEY = "phoenix_mcp_conversations"
# A streamed Agent Chat turn whose closing event was written while the turn was
# live has delivered its result; a client leaving afterwards (Home Assistant
# cancels the handler) does not make its effects uncertain. A failed or
# cancelled delivery of this event still does.
TURN_DELIVERED_EVENT = "done"
# A chat turn's time note opens with this. It rides on the operator's latest message, and
# the conversation log leaves it out of the text it shows as sent.
TIME_CONTEXT_LEAD = "\n\n[Phoenix note: Home Assistant's local time zone is "
CONVERSATION_LOG_DEFAULTS = MappingProxyType({
    "conversation_log_max_entries": 100,
    "conversation_log_max_days": 7,
    "conversation_log_max_mb": 25,
})
CONVERSATION_LOG_LIMITS = MappingProxyType({
    "conversation_log_max_entries": (1, 2000),
    "conversation_log_max_days": (1, 365),
    "conversation_log_max_mb": (1, 250),
})
CONVERSATION_LOG_RESERVE_BYTES = 16384
CONVERSATION_LOG_MAX_NODES = 100000
CONVERSATION_LOG_MAX_DEPTH = 25
CONVERSATION_LOG_FLUSH_SECONDS = 30
CONVERSATION_LOG_ENTRY_BYTES = 1_000_000
CONVERSATION_LOG_PAYLOAD_BYTES = 64_000
# Bytes one tool result may take as the Conversation Log stores it: its text as an
# escaped JSON string inside the JSON-RPC envelope, which the rest leaves room for.
# A larger payload is clipped there, so a read that adds rows up to this budget and
# names the rest stays auditable whole.
TOOL_RESULT_MAX_BYTES = CONVERSATION_LOG_PAYLOAD_BYTES - 512
# Home Companion's context is bounded by its call and result limits rather than a
# smaller guess: every permitted call may return a full-size result, plus room for
# the system prompt, operator notes, the request and the model's own tool calls.
# Anything past it (oversized model output) is withheld for the model to narrow.
HOME_COMPANION_PROMPT_BYTES = 32768
HOME_COMPANION_MAX_CONTEXT_BYTES = HOME_COMPANION_MAX_CALLS * TOOL_RESULT_MAX_BYTES + HOME_COMPANION_PROMPT_BYTES
CONVERSATION_LOG_SCAN_BYTES = 8_000_000
# A payload keeps CONVERSATION_LOG_PAYLOAD_BYTES at most, so a string is scanned
# only this far on the event loop.
CONVERSATION_LOG_TEXT_SCAN_CHARS = 128_000
CONVERSATION_LOG_MAX_EVENTS = 256
CONVERSATION_LOG_MAX_OPERATIONS = 256
CONVERSATION_LOG_MAX_APPROVALS = 128
CONVERSATION_LOG_OUTCOMES = frozenset({
    "allowed", "denied", "invalid_request", "not_found", "not_implemented", "rate_limited",
    "pending_approval", "running", "unknown", "approved", "rejected", "expired", "cancelled",
})
CONVERSATION_LOG_STATUS_PRIORITY = (
    "running", "failed", "denied", "invalid_request", "pending_approval", "unknown",
    "interrupted", "cancelled", "partial", "paused",
)
CONVERSATION_LOG_METADATA = frozenset({
    "request_id", "client_ip", "conversation_id", "session_ref", "provider", "model",
    "access_key_id", "access_key_name", "health_step",
})

# Seconds a refused legacy MCP initialize waits when the access key's own sessions
# are all busy: one frees as soon as its request ends.
MCP_LEGACY_SESSION_BUSY_RETRY_SECONDS = 5


# Health checkup. A grant lasts one hour and Extend adds one more; it never outlives
# HEALTH_GRANT_MAX_SECONDS from its consent without Start Again.
HEALTH_STORAGE_KEY = "phoenix_mcp_health"
# Integrations that are health scanners themselves. Their repairs are second-hand reports, so the
# Health repairs section leaves them out; Phoenix reports the same problems only from Home
# Assistant's own data.
HEALTH_SECOND_HAND_DOMAINS: frozenset[str] = frozenset({"spook", "haghs"})

# Keys Home Assistant's automation and script editor writes empty on every action. An edit that
# leaves one out where the stored entry has it empty changes nothing, so the stored one is kept.
EDITOR_EMPTY_PLACEHOLDER_KEYS: frozenset[str] = frozenset({"metadata", "data"})
# Fired with no data when a re-check changed a finding's status, so an open Health panel reads the report again.
HEALTH_UPDATED_EVENT = "phoenix_mcp_health_updated"
# An integration whose own setup took this long while Home Assistant started is reported (Core
# warns about a setup past 10 s); from the second figure the finding is medium, and only the
# slowest few are reported.
HEALTH_SLOW_START_SECONDS = 20
HEALTH_SLOW_START_MEDIUM_SECONDS = 60
# Energy findings: the days of use a device is ranked by, and the least draw at a device's quietest hour
# that the always-on finding lists.
HEALTH_ENERGY_DAYS = 7
HEALTH_ALWAYS_ON_DEVICE_WATTS = 5
HEALTH_SLOW_START_MAX = 5
# Core's database usage report (2026.12): a scan waits this long for one Core computes, and an
# entity is reported when its states and attributes take both this many megabytes and this share
# of the database; from the medium share the finding is medium. Only the largest few are reported.
HEALTH_DATABASE_USAGE_SECONDS = 45
HEALTH_HEAVY_ENTITY_MEGABYTES = 50
HEALTH_HEAVY_ENTITY_PERCENT = 5
HEALTH_HEAVY_ENTITY_MEDIUM_PERCENT = 20
HEALTH_HEAVY_ENTITY_MAX = 10
# What an integration asks a person to do before an update installs (Core 2026.12): how long
# reading it may take, how many update entities are read, and how long one message may be.
UPDATE_MESSAGES_SECONDS = 10
UPDATE_MESSAGES_MAX_ENTITIES = 20
UPDATE_MESSAGE_MAX_CHARS = 1000
# How much of an update's release notes its approval shows, as Home Assistant's install dialog does.
UPDATE_NOTES_MAX_CHARS = 4000
HEALTH_GRANT_SECONDS = 3600
HEALTH_GRANT_EXTEND_SECONDS = 3600
HEALTH_GRANT_MAX_SECONDS = 8 * 3600
# An approved Health fix does not start with less grant time left than this, so no fix
# is still running when the grant ends, with an unknown outcome.
HEALTH_GRANT_EXECUTION_MARGIN_SECONDS = 120
# How long Core waits for an integration's setup before giving up (homeassistant.setup.SLOW_SETUP_MAX_WAIT);
# a reload runs that setup again and is never cut short, so a reload fix is given that long.
RELOAD_INTEGRATION_WAIT_SECONDS = 300
# Fixes that run longer need their own run time on top: a mesh scan may wait its whole timeout.
HEALTH_EXECUTION_MARGINS = MappingProxyType({
    # One tool maps either network, so it gets the longer of their timeouts. Both fit within a
    # reload's wait, and a map asks for the same time left as a reload, so one figure covers both.
    "scan_radio_network": max(ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS, MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS,
                              RELOAD_INTEGRATION_WAIT_SECONDS) + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
    "enable_zigbee_availability": ZIGBEE2MQTT_RESTART_WAIT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
    "rebuild_zwave_routes": ZWAVE_ROUTES_TIMEOUT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
    "remove_zwave_failed_node": ZWAVE_ROUTES_TIMEOUT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
    "reinterview_radio_device": ZWAVE_INTERVIEW_TIMEOUT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
    "fix_repair": FLOW_PROGRESS_WAIT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
    "reload_integration": RELOAD_INTEGRATION_WAIT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
})
HEALTH_KEY_PREFIX = "health_"
HEALTH_KEY_NAME = "Health checkup"
# Health mode talks plainly whatever Agent Chat's own style and detail are: a repair is
# explained, not performed in character, and Concise would cut the explanation short.
HEALTH_CONVERSATION_STYLE = CONVERSATION_STYLE_DIRECT
HEALTH_DETAIL_LEVEL = DETAIL_LEVEL_BALANCED
# Audit source of the scanner's own reads; Agent Chat turns keep the chat's source.
HEALTH_CLIENT_IP = "health"
# What one Health model call does, kept with its Conversation Log entry so the panel names the entry.
HEALTH_LOG_STEPS = frozenset({"review", "control", "summary", "translate", "decision", "replacement", "updates"})
# The Health-only read that hands the agent one finding, as untrusted data.
HEALTH_FINDING_TOOL = "get_health_finding"
# The Health-only Security Checkup repair, and the capability that sends each use to an administrator:
# Confirm for a Health grant, absent (so Deny) on every other key.
HEALTH_SECURITY_FIX_TOOL = "fix_security_finding"
HEALTH_SECURITY_FIX_CAP = "cap_security_repair"
# What a Health grant may read; its write tools come from the fix-kind table.
HEALTH_READ_TOOLS = frozenset({
    "search_entities", "get_state", "describe_entity", "describe_area", "get_device", "list_devices",
    "list_areas", "list_floors", "list_labels",
    "get_overview", "get_history", "get_statistics", "get_logs", "get_log_detail", "get_repairs",
    "get_system_health", "check_ha_config", "list_integrations", "list_automations", "list_scripts",
    "list_scenes", "get_automation", "get_script", "get_scene", "get_automation_traces",
    "validate_automation_or_script", "get_relationships", "list_dashboards", "get_dashboard_config",
    "render_template", "get_approval_status", "get_health_finding", "get_radio_network", "get_yaml_config",
})
