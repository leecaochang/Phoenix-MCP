"""Runtime data container for the Phoenix MCP integration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

from .agent_recovery import AgentRecovery
from .config_recovery import ConfigurationRecovery
from .dashboard_resource_ownership import DashboardResourceOwnership
from .health.store import HealthStore
from .audit import AuditLog
from .conversation_log import ConversationLog
from .routing.command_routing import CommandRouting
from .routing.decision_shadow import DecisionShadow
from .routing.decision_budget import DecisionRequestBudget
from .routing.routing_statistics import RoutingStatistics
from .template_limits import TEMPLATE_WORKER_CONCURRENCY
from .card_catalog import CardCatalogStore
from .rate_limiter import RateLimiter
from .access_key_store import AccessKeyStore
from .oauth_flow import OAuthRuntime
from .oauth_grants import OAuthGrantStore
from .rules import GlobalRules
from .version_store import VersionStore

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .health.manager import HealthManager
    from .mesa import MesaRuntime, MesaStorage
    from .logger_control import LoggerOverrideManager
    from .tools.calendar import CalendarWriteJournal


@dataclass
class DurableState:
    """The one owner of every Phoenix storage file for this process.

    Each object rewrites its whole file from memory, so a reload keeps this state and rebuilds
    only the registrations around it; a running handler cannot restore a revoked key.
    """

    store: AccessKeyStore
    audit: AuditLog
    conversations: ConversationLog
    versions: VersionStore
    card_catalog: CardCatalogStore
    config_recovery: ConfigurationRecovery
    agent_recovery: AgentRecovery
    dashboard_resources: DashboardResourceOwnership
    routing_statistics: RoutingStatistics
    decision_budget: DecisionRequestBudget
    calendar_writes: CalendarWriteJournal
    oauth_grants: OAuthGrantStore = field(default_factory=OAuthGrantStore)
    health: HealthStore = field(default_factory=HealthStore)
    rules: GlobalRules = field(default_factory=GlobalRules)
    # Set by the first load that succeeds. A load that failed leaves nothing here, so the
    # next reload reads the file again, which is how a repaired store comes back.
    mesa: MesaStorage | None = None
    # Claims stay valid across a reload because the handlers that hold them keep
    # running: an execution marker with a claim here has not been interrupted.
    approvals_in_progress: set[str] = field(default_factory=set)
    # Set once the recovery that belongs to a new process has run. Only that run
    # may treat what it finds as left over from a previous process.
    startup_recovery_done: bool = False


@dataclass
class PhoenixData:
    """Runtime state stored in hass.data[DOMAIN]. Not persisted across HA restarts.

    All mutable shared state (counters, caches) lives here so it is accessible
    from views, sensors, and __init__ callbacks without globals.
    """

    store: AccessKeyStore
    rate_limiter: RateLimiter
    audit: AuditLog
    # The HomeAssistant instance, set in __init__. Optional for direct
    # constructions; fires bus events (e.g. phoenix_mcp_config_changed).
    hass: HomeAssistant | None = None
    # Configuration version history. Always present: __init__ supplies a
    # persistent store; direct constructions get an in-memory default.
    versions: VersionStore = field(default_factory=VersionStore)
    conversations: ConversationLog = field(default_factory=ConversationLog)
    home_companion_active: set[str] = field(default_factory=set)
    command_routing: CommandRouting = field(default_factory=CommandRouting)
    decision_shadow: DecisionShadow = field(default_factory=DecisionShadow)
    decision_budget: DecisionRequestBudget = field(default_factory=DecisionRequestBudget)
    routing_statistics: RoutingStatistics = field(default_factory=RoutingStatistics)
    config_recovery: ConfigurationRecovery = field(default_factory=ConfigurationRecovery)
    agent_recovery: AgentRecovery = field(default_factory=AgentRecovery)
    dashboard_resources: DashboardResourceOwnership = field(default_factory=DashboardResourceOwnership)
    # Health checkup settings, report and grant records; the manager owns grants and scans.
    health_store: HealthStore = field(default_factory=HealthStore)
    health: HealthManager | None = None
    calendar_writes: CalendarWriteJournal | None = None
    # Which Lovelace cards this instance can render, harvested by the panel
    # frontend. Always present: __init__ supplies a persistent store; direct
    # constructions get an in-memory default that reads as never-harvested.
    card_catalog: CardCatalogStore = field(default_factory=CardCatalogStore)
    # Approved OAuth sign-ins. __init__ supplies the persistent store; direct
    # constructions keep them in memory.
    oauth_grants: OAuthGrantStore = field(default_factory=OAuthGrantStore)
    # OAuth sign-in windows, pending requests and codes: memory only.
    oauth: OAuthRuntime = field(default_factory=OAuthRuntime)
    # Media-source IDs of the images each access key generated, by key id: memory only.
    generated_images: dict[str, list[str]] = field(default_factory=dict)
    # The global rules every access key is held to. __init__ supplies the persistent
    # rules; direct constructions start with none, in memory.
    rules: GlobalRules = field(default_factory=GlobalRules)
    # MESA semantic-safety runtime (store, resolver, enforcer, validator).
    # None only if MESA setup failed; views guard accordingly.
    mesa: MesaRuntime | None = None
    # Distinguishes an explicit MESA-off configuration from a runtime that
    # failed to initialize. State-changing MESA gates fail closed only for the
    # latter while advisory or enforced mode remains configured.
    mesa_setup_failed: bool = False
    # Process-global manager is also kept under its own hass.data key, so a
    # Phoenix config-entry reload cannot strand a timed logger restoration.
    logger_control: LoggerOverrideManager | None = None
    # Tracks the monotonic time of the last rate-limit notification per access key
    # to enforce the one-per-minute throttle on phoenix_mcp_rate_limited bus events.
    rate_limit_notified: dict[str, float] = field(default_factory=dict)
    # Per client address: the monotonic start of its refused-key log window and the refusals
    # counted since, oldest address first. Memory only.
    refused_key_addresses: dict[str, tuple[float, int]] = field(default_factory=dict)
    # settings_version already advised per access key, so the stale-tool-list notice
    # fires once per staleness epoch (a fresh tools/list clears the entry). In
    # memory only; after a restart the worst case is one repeated advisory.
    stale_tools_advised: dict[str, str] = field(default_factory=dict)
    # The tool names each access key's client was last given by tools/list, so a
    # settings change that leaves them as they were is not advised as a reconnect.
    announced_tools: dict[str, frozenset[str]] = field(default_factory=dict)
    # In-memory request/denied/rate-limit counters keyed by access key ID.
    access_key_counters: dict[str, dict[str, int]] = field(default_factory=dict)
    # Approval IDs whose saved action is currently mid-execution. Guards
    # _approve_approval against a concurrent double-approve re-running the same
    # side effect. The durable execution_started_at marker handles process loss.
    approvals_in_progress: set[str] = field(default_factory=set)
    # Core wipe sets this under the access-key-store lock after confirming there is no
    # live or interrupted approval execution. Approval dispatch checks it under
    # the same lock until the wipe has removed the records.
    core_wipe_in_progress: bool = False
    template_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(TEMPLATE_WORKER_CONCURRENCY))
    entity_tree_cache: dict | None = None
    entity_tree_cache_valid: bool = False
    entity_tree_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Serializes a global-settings write with the live registrations it changes.
    # The access-key-store lock protects persistence only; releasing it before route,
    # Assist, MESA, or injector reconciliation lets an older PATCH finish after a
    # newer one and put runtime state back on the obsolete generation.
    settings_update_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Keyed by access key name slug; values are the list of PhoenixAccessKeySensor instances.
    platform_entities: dict[str, list] = field(default_factory=dict)
    # Keyed by access key ID for fast sensor lookup during counter updates.
    access_key_id_sensors: dict[str, list] = field(default_factory=dict)
    async_add_entities_cb: Callable | None = None
    # Per-access-key expiry timers. Values are cancel callbacks from hass.async_call_later.
    expiry_timers: dict[str, Callable] = field(default_factory=dict)
    # Callbacks wired by __init__.py to decouple sensor lifecycle from views.
    async_on_access_key_created: Callable | None = None
    async_on_access_key_archived: Callable | None = None
    # Set to True once client routes have been registered; prevents duplicate registration.
    routes_registered: bool = False
    # Registers the agent-facing views when setup skipped them (kill switch on).
    # Called by the admin settings PATCH when the kill switch is deactivated and
    # by the core wipe.
    async_register_routes: Callable | None = None
    # Unregister callback for the Assist bridge llm.API (assist_api.py), set when
    # the API is registered. None when unregistered (kill switch on, unsupported HA).
    assist_api_unregister: Callable | None = None
    # Re-syncs the Phoenix MCP voice conversation agent (voice_agent.py) to current settings
    # + kill switch. Set in __init__ (captures hass+entry); called by the admin
    # settings PATCH when voice_agent_* or the kill switch changes.
    async_sync_voice_agent: Callable | None = None
    # The conversation platform's add callback (conversation.py) while it is set up, and the
    # live voice conversation entity while it exists.
    async_add_voice_entity: Callable | None = None
    voice_entity: object | None = None
    # Adds/removes the Phoenix MCP AI Task entity (ai_task.py) to match current settings, so
    # it exists only while fully configured. Set by the ai_task platform's setup
    # (captures hass+entry+async_add_entities); called by the admin settings PATCH,
    # revoke/expiry, provider delete, and wipe when ai_task_* or a bound target changes.
    async_sync_ai_task: Callable | None = None
    # The live Phoenix MCP Data Generation, Decisions and Image Generation entities while each
    # exists (None otherwise). Tracked so the sync can remove them; the source of truth for
    # "does the entity currently exist".
    ai_task_entity: object | None = None
    ai_evaluate_entity: object | None = None
    ai_image_entity: object | None = None
    # The model that answered the last successful ai_task.evaluate call, shown on the Decisions
    # entity so an automation can tell when a followed alias moved to a new revision.
    decision_evaluation_model: str | None = None
    # Called by the admin settings PATCH when audit_flush_interval changes, so
    # the periodic flush timer picks up the new interval immediately.
    reschedule_audit_flush: Callable | None = None
    # Debounce state for per-request sensor writes (helpers.update_access_key_counter):
    # access key IDs with unwritten counter changes, and the pending flush cancel.
    sensor_write_dirty: set[str] = field(default_factory=set)
    sensor_flush_cancel: Callable | None = None
    # Set to True by async_unload_entry. Views check this before accessing store/audit
    # to avoid KeyError 500s after unload (HA does not expose a view unregister API).
    shutting_down: bool = False
    # Platforms this entry forwarded, so unload can unload exactly those.
    forwarded_platforms: set[str] = field(default_factory=set)
    # Direct constructions are ready by default. Real setup
    # passes False and publishes readiness only after every mandatory step has
    # completed. Permanent aiohttp routes refuse while this is false.
    ready: bool = True
    # Legacy Streamable HTTP sessions, keyed by the cryptographically random
    # Mcp-Session-Id returned from initialize.
    mcp_sessions: dict[str, dict] = field(default_factory=dict)
