"""Check a translated locale file against the English catalog.

Every failure mode this guards is SILENT at runtime, which is why it exists.
Home Assistant compares each translated string's {placeholder} set against
English and deletes the key when they differ (helpers/translation.py), falling
back to English without telling anyone. A key the translator misspelled is
never used. A code payload that got translated along with the prose around it
produces instructions that cannot work. None of that shows up as an error in
the log the operator reads.

Run: python scripts/i18n_check_locale.py zh-Hans
Exits non-zero on any problem, and prints a coverage summary either way.
"""

from __future__ import annotations

import json
import pathlib
import re
import string
import sys
from collections import Counter

REPO = pathlib.Path(__file__).resolve().parent.parent
PACKAGE = REPO / "custom_components" / "phoenix_mcp"
CATALOGS = PACKAGE / "catalogs"
TRANSLATIONS = PACKAGE / "translations"

# Sections the panel and HA actually read, including translated sensor states, and the
# Guide's tool reference text, which the panel build reads.
SECTIONS = ("config", "entity", "issues", "panel", "notification", "voice", "guideTools")

# Text only a translated Guide shows: a language carries it exactly when it has its own
# copy of the page the section belongs to, and its readers otherwise read the English pages.
GUIDE_SECTIONS = {"guideTools": "topic.tools.md"}
GUIDE_TOPICS = REPO / "frontend_src" / "guide" / "topics"


def has_own_guide_page(language: str, section: str) -> bool:
    """Whether the language translates the Guide page a Guide-only section serves."""
    return language == "en" or (GUIDE_TOPICS / language / GUIDE_SECTIONS[section]).is_file()

# Which directory each section is stored in. To a translator, and to every check
# in this file, there is ONE catalog per language; it is split across two
# directories only because hassfest validates translations/ against a closed set
# of Home Assistant categories and errors on anything else, which fails the HACS
# submission. So Phoenix's own sections live in catalogs/ and HA's own stay put.
# Both halves are checked here: config is translated too, and omitting it from
# the sweep would silently disable the guards that cover it.
SECTION_DIRS = {
    "config": TRANSLATIONS,
    "entity": TRANSLATIONS,
    "issues": TRANSLATIONS,
    "panel": CATALOGS,
    "notification": CATALOGS,
    "voice": CATALOGS,
    "guideTools": CATALOGS,
}


def load(language: str) -> dict:
    """One language's whole catalog, both halves merged into one document.

    The section names are disjoint across the two files, so the merge is exact.
    A missing file contributes nothing (a locale need not translate every half).
    """
    doc: dict = {}
    for directory in (CATALOGS, TRANSLATIONS):
        path = directory / f"{language}.json"
        if path.exists():
            doc.update(json.loads(path.read_text(encoding="utf-8")))
    return doc


def languages() -> list[str]:
    """Every shipped locale, from either half. en is the source, not a locale."""
    stems = {p.stem for d in (CATALOGS, TRANSLATIONS) for p in d.glob("*.json")}
    return sorted(s for s in stems if s not in ("en", "strings"))

# No whole section is exempt.
KEEP_ENGLISH_SECTIONS: tuple[str, ...] = ()

# Individual keys that stay English, with the reason grouped so the next person
# can tell a decision from an oversight. Absence from the locale file IS the
# mechanism: HA falls back per key.
# Character conversation styles and their catalog label suffixes (see KEEP_ENGLISH).
_ENGLISH_ONLY_STYLE_LABELS = {
    "sarcastic": "Sarcastic", "caveman": "Caveman", "pirate": "Pirate", "butler": "Butler",
    "shakespearean": "Shakespearean", "drama_queen": "DramaQueen",
    "grumpy_teenager": "GrumpyTeenager", "nature_documentary": "NatureDocumentary",
    "starship_computer": "StarshipComputer", "noir_detective": "NoirDetective",
}

KEEP_ENGLISH: dict[str, tuple[str, ...]] = {
    # The guardrail modes and the permission states (READ/WRITE/DENY/INHERIT) are
    # translated, not kept English. Home Assistant itself translates entity states
    # for display while hass.states keeps the English slug, so "translate the
    # label, leave the raw value raw" is the HA-native pattern.
    #
    # Proper nouns with nothing to translate.
    "proper nouns": (
        "panel.workspace.homeAssistant",
        "notification.approval.title",
        "config.step.user.title",
        # Edition names: the Marketplace keeps its English name in every Phoenix catalog.
        "panel.settings.editionMarketplace",
        "panel.settings.editionPro",
        "panel.settings.infoProEditionLink",
    ),
    # A bare placeholder. Nothing to translate, and a byte-identical copy would
    # just be one more entry to keep in step for no benefit.
    "pure placeholder": (
        "panel.version.size",
    ),
    # The permission buttons' letters are fixed symbols the Guide names in every
    # language; each button's accessible name and tooltip are translated.
    "permission letters": (
        "panel.perms.letterGrey",
        "panel.perms.letterYellow",
        "panel.perms.letterGreen",
        "panel.perms.letterRed",
    ),
    # Character conversation styles work only in English replies (owner decision): a
    # reply in another language uses Direct, so their names and spoken sentences stay
    # English. Their Help text is translated, so every reader learns that limit.
    "English-only conversation styles": tuple(
        [f"panel.settings.style{label}" for label in _ENGLISH_ONLY_STYLE_LABELS.values()]
        + [f"voice.companion_{kind}_{style}" for style in _ENGLISH_ONLY_STYLE_LABELS
           for kind in ("accepted", "count", "power_on", "power_off", "verified",
                        "count_groups", "count_scope", "readings")]
    ),
}

KEEP_ENGLISH_KEYS = {key for group in KEEP_ENGLISH.values() for key in group}

# The permission tree keeps compact English buttons N/R/W/D. Every translated
# tooltip must begin with the English word represented by that letter so the
# relationship remains intelligible in a narrow control.
MNEMONICS: dict[str, str] = {
    "panel.perms.selGrey": "None",
    "panel.perms.selYellow": "Read",
    "panel.perms.selGreen": "Write",
    "panel.perms.selRed": "Deny",
}

# Substrings that must survive verbatim into the translation because something
# outside the catalog compares against them or a user is meant to type or read
# them literally. <code> spans are checked automatically and are not listed.
LITERALS: dict[str, tuple[str, ...]] = {
    # Official provider brands retain their spelling in every locale.
    "panel.settings.providerMiMo": ("Xiaomi MiMo",),
    "panel.settings.providerTencent": ("Tencent Cloud TokenHub",),
    # WipeConfirmModal compares typed !== "WIPE" and its placeholder attribute
    # is a hardcoded literal, so a translated WIPE tells the operator to type
    # something the button will never accept.
    "panel.settings.wipeTypeConfirm": ("WIPE",),
    "panel.caps.cap_filesystem.description": ("www/", "themes/", "custom_templates/"),
    # YAML tags and setup values the operator has to recognize or type exactly.
    "panel.adminError.restoreYamlTags": ("!secret", "!include"),
    "panel.adminError.providerOllamaUnreachable": ("Ollama", "OLLAMA_HOST=0.0.0.0", "11434", "localhost"),
    "panel.adminError.providerOllamaCloudUnreachable": ("Ollama Cloud",),
    "panel.adminError.providerFireworksInactive": ("Fireworks",),
    "panel.adminError.providerQwenWrongEndpoint": ("Qwen", "404", "/apps/anthropic"),
    # These echo an API field name back at the caller; translating it would name
    # a field that does not exist in the request body.
    "panel.adminError.expiresImmutable": ("expires_at",),
    "panel.adminError.badExpiresAt": ("expires_at",),
    "panel.adminError.nameRequired": ("name",),
    "panel.accessKeys.namePlaceholder": ("my_access_key",),
    # ai_task.py hardcodes each entity's _attr_name; the entities are not
    # localized, so a translated mention would name something the operator
    # cannot find in Home Assistant.
    "panel.settings.aiTaskDefaultSetToast": ("Phoenix MCP Data Generation",),
    "panel.settings.aiTaskDefaultReplacedToast": ("Phoenix MCP Data Generation",),
    "panel.settings.aiTaskDefaultClearedToast": ("Phoenix MCP Data Generation",),
    "panel.settings.aiImageDefaultSetToast": ("Phoenix MCP Image Generation",),
    "panel.settings.aiImageDefaultReplacedToast": ("Phoenix MCP Image Generation",),
    "panel.settings.aiImageDefaultClearedToast": ("Phoenix MCP Image Generation",),
}

# Values a locale may legitimately leave byte-identical to English. Anything
# else that matches English exactly is almost certainly a copy that was never
# translated, which nothing at runtime would ever report.
ALLOW_IDENTICAL = frozenset({
    "panel.guide.proBadge",           # the edition's mark, "PRO", the same in every language
    "panel.common.labelValue",        # placeholders only: "{label}: {value}"
    "voice.local_state",              # placeholders only: "{name}: {state}."
    "panel.settings.selectedOptionHelp",  # placeholders only: "{option}: {description}"
    # "AI generated images" is the title Home Assistant gives its AI Task media folder, in English only.
    "panel.conversations.pictureMediaPath",
    # Home Assistant's own name for its Media panel, which several languages also call "Media".
    "panel.conversations.mediaPanel",
    "panel.settings.modelWithMode",   # "{model} ({mode})": placeholders and brackets only
    "panel.approvals.previewEntityNamed",  # "{name} ({id})": placeholders and brackets only
    "panel.health.askItem",           # "{name} ({ref})": placeholders and brackets only
    "panel.perms.colId",              # "ID"
    "panel.health.exportColId",       # "ID"
    "panel.health.usedByAssist",      # "Assist", Home Assistant's name for its voice assistant in every language
    "panel.accessKeys.namePlaceholder",   # "my_access_key", a literal example value
    "panel.changes.typeEsphomeYaml",  # "ESPHome YAML": a product name plus a format name
    "panel.accessKeys.tabOAuth",      # "OAuth", a protocol name used as a tab label
    "guideTools.groups.esphome",      # "ESPHome", a product name as a Guide page title
    "guideTools.groups.home-companion",  # "Home Companion", a Phoenix-owned name kept in English
    # Product and plan names are proper nouns rather than translatable prose.
    "panel.settings.agentcliZaiCoding",
    "panel.settings.agentcliZaiStandard",
    "panel.settings.agentcliMimoTokenPlan",
    "panel.settings.agentcliMimoTokenPlanSingapore",
    "panel.settings.agentcliMimoTokenPlanEurope",
    "panel.settings.agentcliOpenCodeConsole",
    "panel.settings.providerAnthropic",
    "panel.settings.providerCerebras",
    "panel.settings.providerCloudflare",
    "panel.settings.providerDeepSeek",
    "panel.settings.providerFireworks",
    "panel.settings.providerGemini",
    "panel.settings.providerGrok",
    "panel.settings.providerGroq",
    "panel.settings.providerKimi",
    "panel.settings.providerInfron",
    "panel.settings.providerAzure",
    "panel.settings.providerBedrock",
    "panel.settings.providerMeta",
    "panel.settings.providerMiniMax",
    "panel.settings.providerMistral",
    "panel.settings.providerMiMo",
    "panel.settings.providerTencent",
    "panel.settings.providerNvidia",
    "panel.settings.providerOpenCodeZen",
    "panel.settings.providerOpenAI",
    "panel.settings.providerOpenRouter",
    "panel.settings.providerQwen",
    "panel.settings.providerTogether",
    "panel.settings.providerZai",
    # Site names retain their conventional spelling in several locales.
    "panel.settings.agentcliSingapore",
    "panel.settings.agentcliGuangzhou",
    "panel.settings.agentcliSiliconValley",
})

# Cognates that are valid in one language but must not exempt the same key in
# every other locale. A global allowlist would let an untranslated Korean or
# Chinese value such as "Token" pass silently.
ALLOW_IDENTICAL_BY_LANGUAGE: dict[str, frozenset[str]] = {
    "da": frozenset({
        "panel.health.evidenceDatabaseMegabytes",  # "Database (MB)", the same word in this language
        "panel.health.usedByDashboards",  # "Dashboards", as this language names them
        "panel.health.usedByScripts",  # "Scripts", as this language names them
        "panel.health.kindApp",  # "App", the Kind filter's name in this language
        "panel.health.kindBlueprint",  # "Blueprint", the Kind filter's name in this language
        "panel.health.kindDashboard",  # "Dashboard", the Kind filter's name in this language
        "panel.health.kindIntegration",  # "Integration", the Kind filter's name in this language
        "panel.health.kindScene",  # "Scene", the Kind filter's name in this language
        "panel.health.kindScript",  # "Script", the Kind filter's name in this language
        "panel.health.nameDatabase",  # "Database", the same word in this language
        "panel.health.nameDisk",  # "Disk", the same word in this language
        "panel.health.nameProcessor",  # "Processor", the same word in this language
        "panel.oauth.appName",  # "App", the same word in this language
        "panel.health.colApp",  # "App", as this language names an app
        "panel.health.colProcessor",  # "Processor (%)", the same word in this language
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.readingProblem",  # "Problem", Home Assistant's term for a problem sensor that is on
        "panel.health.evidenceIntegrationEntry",  # "Integration", as Danish writes it
        "panel.health.replacementFor",  # the same word in this language
        "panel.health.excludeKindIntegration",  # Danish writes Integration as English does
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.sectionApps",  # "Apps", Home Assistant's Danish term
        "panel.health.evidenceVersion",  # "Version", the same word in this language
        "panel.health.evidenceClient",
        "panel.health.setModel",
        "panel.health.colStatus",
        "panel.health.excludeLabels",
        "panel.health.sectionDatabase",
        "panel.health.sectionSystem",
        "panel.approvals.previewKindScript",  # "Scripts ({count})", Home Assistant's Danish term
        "panel.approvals.previewFieldNote",  # "Note", Home Assistant's Danish term
        "panel.settings.colorTheme.aubergine",  # "Aubergine", the color's own name in this language
        "entity.sensor.status.name",  # "Status", the same word in this language
        "panel.settings.agentcliRegionCa",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionJp",  # Region name or label spelled the same as English in this language.
        "panel.changes.typeLabel",  # "Label", Home Assistant's Danish term
        "panel.health.excludeKindLabel",  # "Label", Home Assistant's Danish term
        "panel.selectBy.menu",  # "Filter", the same word in this language
        "panel.guide.title",  # "Guide", the same word in this language
        # Bare templates and shared technical fragments with no prose to translate.
        "panel.accessKeys.secondsShort",  # "{n}s", the seconds unit is "s" in Danish
        "panel.agentchat.approvalReason",  # " - {reason}", a bare separator fragment
        "panel.agentchat.toolResult",  # "<code>{name}</code>: {summary}", no prose to translate
        # Product and feature names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        # Danish spells or borrows these exactly as English does. Each is the
        # word a Danish reader sees, not an untranslated sentence.
        "panel.accessKeys.colStatus",  # "Status", the access-key status column
        "panel.agentchat.levelMinimal",  # "Minimal"
        "panel.agentchat.model",  # "Model"
        "panel.agentchat.resultOk",  # "ok"
        "panel.agentchat.send",  # "Send", the Danish imperative
        "panel.agentchat.stop",  # "Stop", the Danish imperative
        "panel.approvalSummary.named.kind.scene",  # "scene", the HA entity type
        "panel.approvalSummary.named.kind.script",  # "script", the HA entity type
        "panel.approvals.energyGas",  # "Gas"
        "panel.approvals.metaStatus",  # "Status"
        "panel.changes.colType",  # "Type"
        "panel.changes.typeBlueprint",  # "Blueprint"
        "panel.changes.typeScene",  # "Scene"
        "panel.changes.typeScript",  # "Script"
        "panel.common.diff",  # "Diff"
        "panel.conversations.modelLabel",  # "Model"
        "panel.perms.colType",  # "Type"
        "panel.routing.accountModel",  # "Model for {name}", correct Danish with the placeholder kept
        "panel.selectBy.integration",  # "Integration"
        "panel.rules.levelIntegration",  # "Integration"
        "panel.selectBy.label",  # "Label"
        "panel.settings.model",  # "Model"
        "panel.wizard.agentTablist",  # "Agent"
        "panel.wizard.stepPersona",  # "Persona"
        "panel.wizard.stepTest",  # "Test"
        "panel.accessKeys.cardPersona",  # "Persona"
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.conversations.prompt",  # "Prompt", the established loanword
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
    "de": frozenset({
        "panel.health.usedByDashboards",  # "Dashboards", as this language names them
        "panel.health.kindApp",  # "App", the Kind filter's name in this language
        "panel.health.kindAutomation",  # "Automation", the Kind filter's name in this language
        "panel.health.kindBlueprint",  # "Blueprint", the Kind filter's name in this language
        "panel.health.kindDashboard",  # "Dashboard", the Kind filter's name in this language
        "panel.health.kindIntegration",  # "Integration", the Kind filter's name in this language
        "panel.health.colTemplate",  # "Template", the same word in this language
        "panel.health.evidenceTemplateSpots",  # "Templates", the same word in this language
        "panel.changes.typeAutomation",  # "Automation", the same word in this language
        "panel.conversations.execution",  # "Tools: {outcome}", the same word in this language
        "panel.conversations.prompt",  # "Prompt", the same word in this language
        "panel.health.nameBackups",  # "Backups", the same word in this language
        "panel.health.colApp",  # "App", as this language names an app
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.readingProblem",  # "Problem", Home Assistant's term for a problem sensor that is on
        "panel.health.evidenceIntegrationEntry",  # "Integration", as German writes it
        "panel.health.excludeKindIntegration",  # German writes Integration as English does
        "panel.health.excludeKindLabel",  # German uses Label, Home Assistant's own German term
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.sectionApps",  # "Apps", Home Assistant's German term
        "panel.health.evidenceRepository",  # "Repository", Home Assistant's German term
        "panel.health.evidenceVersion",  # "Version", the same word in this language
        "panel.health.evidenceClient",
        "panel.health.evidenceRestarts",
        "panel.health.colStatus",
        "panel.health.excludeLabels",
        "panel.health.sectionSystem",
        "panel.health.sectionUpdates",
        "panel.approvals.previewKindDashboard",  # "Dashboards ({count})", Home Assistant's German term
        "panel.wizard.oauthClaudeCodeTitle",  # "In Claude Code", the same preposition in German plus a product name
        "panel.common.codeBlock",  # "Code", the same word in German
        "panel.settings.colorTheme.aubergine",  # "Aubergine", the color's own name in this language
        "entity.sensor.status.name",  # "Status", the same word in this language
        "panel.settings.agentcliRegionJp",  # Region name or label spelled the same as English in this language.
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.selectBy.menu",  # "Filter", the same word in this language
        "panel.workspace.horizontal",  # "Horizontal"
        "panel.changes.typeLabel",  # "Label"
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
        "panel.settings.agentcliRegion",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionChina",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionGlobal",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliZaiChina",  # Region name or label spelled the same as English in this language.
        "voice.companion_group_targets",  # "in" and the placeholder order are shared grammar.
        # German spells these the same as English: shared loanwords, technical
        # terms, HA concepts, and units. Each is a genuine cognate, not an
        # untranslated string.
        "panel.agentchat.approvalReason",      # " - {reason}", a bare separator fragment
        "panel.agentchat.levelMinimal",        # "Minimal"
        "panel.agentchat.toolResult",          # "<code>{name}</code>: {summary}", no prose to translate
        "panel.approvals.energyGas",           # "Gas"
        "panel.approvals.energySolar",         # "Solar"
        "panel.approvals.metaStatus",          # "Status"
        "panel.approvals.metaTool",            # "Tool"
        "panel.caps.cap_backup.label",         # "Backup"
        "panel.changes.typeBlueprint",         # "Blueprint"
        "panel.changes.typeDashboard",         # "Dashboard"
        "panel.common.diff",                   # "Diff"
        "panel.perms.colName",                 # "Name"
        "panel.selectBy.integration",          # "Integration"
        "panel.rules.levelIntegration",          # "Integration"
        "panel.selectBy.label",                # "Label"
        "panel.accessKeys.cardPersona",            # "Persona"
        "panel.accessKeys.colName",                # "Name"
        "panel.accessKeys.colStatus",              # "Status"
        "panel.accessKeys.secondsShort",           # "{n}s", the seconds unit is "s" in German
        "panel.wizard.agentTablist",           # "Agent"
        "panel.wizard.nameLabel",              # "Name"
        "panel.wizard.stepPersona",            # "Persona"
        "panel.wizard.stepTest",               # "Test"
    }),
    "fi": frozenset({
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.powerDockerApi",  # "Docker API", as Home Assistant writes it
        "panel.settings.agentcliRegionAu",  # Region name or label spelled the same as English in this language.
        # Bare templates and shared technical fragments with no prose to translate.
        "panel.accessKeys.secondsShort",  # "{n}s", the seconds unit is "s" in Finnish
        "panel.agentchat.approvalReason",  # " - {reason}", a bare separator fragment
        "panel.agentchat.toolResult",  # "<code>{name}</code>: {summary}", no prose to translate
        # Product and feature names kept in English, as the localized READMEs do.
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        # Finnish uses these loanwords unchanged; each is the word a Finnish
        # reader sees, not an untranslated sentence.
        "panel.accessKeys.cardPersona",  # "Persona", the established UX loanword
        "panel.agentchat.resultOk",  # "ok"
        "panel.wizard.stepPersona",  # "Persona"
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
    "fr": frozenset({
        "panel.health.usedByScripts",  # "Scripts", as this language names them
        "panel.health.kindAction",  # "Action", the Kind filter's name in this language
        "panel.health.kindBlueprint",  # "Blueprint", the Kind filter's name in this language
        "panel.health.kindScript",  # "Script", the Kind filter's name in this language
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.locationSection",  # the same word in this language
        "panel.health.sectionNumber",  # the same word in this language
        "panel.health.evidenceDrivers",  # "Cause", the same word in French
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceVersion",  # "Version", the same word in this language
        "panel.health.evidenceDocumentation",  # "Documentation", the same word in this language
        "panel.health.sectionBatteries",
        "panel.health.durationMinutes.one",  # "{count} minute", the same word in French
        "panel.health.durationMinutes.other",  # "{count} minutes", the same word in French
        "panel.routing.localAccount",  # "Local", the same word in this language
        "panel.settings.providerLocalSystemOne",  # "Local / System One", the same words in this language
        "panel.approvals.previewKindScript",  # "Scripts ({count})", Home Assistant's French term
        "panel.approvals.previewFieldNote",  # "Note", Home Assistant's French term
        "panel.approvals.previewPathSection",  # "section {number}", Home Assistant's French term
        "panel.approvals.previewPathBadge",  # "badge {number}", Home Assistant's French term
        "panel.common.codeBlock",  # "Code", the same word in French
        "panel.settings.colorTheme.aubergine",  # "Aubergine", the color's own name in this language
        "panel.approvals.detailTabArgs",       # "Arguments", the French word
        "panel.settings.agentcliRegionCa",  # Region name or label spelled the same as English in this language.
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.approvals.previewRoleCondition",  # "condition", Home Assistant's French term
        "panel.approvals.previewRoleAction",  # "action", Home Assistant's French term
        "panel.caps.cap_notify.label",  # "Notifications"
        "panel.guide.title",  # "Guide", the same word in this language
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
        "panel.settings.agentcliRegionEu",  # Region name or label spelled the same as English in this language.
        "panel.conversations.conversation",  # French cognate: Conversation.
        "panel.conversations.sourceLabel",  # Shared technical term or cognate.
        "panel.settings.agentcliSite",  # French cognate: Site.
        "panel.approvalSummary.named.kind.script",  # HA entity type: "script"
        "panel.changes.typeBlueprint",              # HA term: "Blueprint"
        "panel.changes.typeScript",                 # "Script"
        "panel.notifications.title",                # "Notifications"
        "panel.accessKeys.expiryMinutes",               # "Minutes"
        "panel.version.loc.section",                # "section {index}"
        "panel.wizard.agentTablist",                # "Agent"
        "panel.wizard.expiryMinutes",               # "Minutes"
    }),
    "es": frozenset({
        "panel.health.usedByScripts",  # "Scripts", as this language names them
        "panel.health.kindScript",  # "Script", the Kind filter's name in this language
        "panel.conversations.prompt",  # "Prompt", the same word in this language
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.appError",  # "Error", the same word in this language
        "panel.routing.localAccount",  # "Local", the same word in this language
        "panel.settings.providerLocalSystemOne",  # "Local / System One", the same words in this language
        "panel.approvals.previewKindScript",  # "Scripts ({count})", Home Assistant's Spanish term
        "panel.agentchat.errorLabel",  # "Error", the same word in Spanish
        "panel.settings.agentcliRegionAu",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionIn",  # Region name or label spelled the same as English in this language.
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.workspace.general",  # "General"
        "panel.workspace.horizontal",  # "Horizontal"
        "panel.workspace.vertical",  # "Vertical"
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
        "panel.settings.agentcliRegionChina",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionGlobal",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliZaiChina",  # Region name or label spelled the same as English in this language.
        "panel.agentchat.announceError",
        "panel.agentchat.approvalReason",
        "panel.agentchat.resultError",
        "panel.agentchat.toolResult",
        "panel.approvalSummary.named.kind.script",
        "panel.approvals.energyGas",
        "panel.approvals.energySolar",
        "panel.changes.typeScript",
        "panel.common.no",
        "panel.settings.providerOllamaLocal",
        "panel.accessKeys.cardPersona",
        "panel.wizard.stepPersona",
    }),
    "it": frozenset({
        "panel.health.evidenceDatabaseMegabytes",  # "Database (MB)", the same word in this language
        "panel.health.kindApp",  # "App", the Kind filter's name in this language
        "panel.health.kindScript",  # "Script", the Kind filter's name in this language
        "panel.conversations.prompt",  # "Prompt", the same word in this language
        "panel.health.evidenceRepository",  # "Repository", the same word in this language
        "panel.health.evidenceFile",  # "File", the same word in this language
        "panel.health.nameDatabase",  # "Database", the same word in this language
        "panel.health.colApp",  # "App", as this language names an app
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.excludeKindArea",  # Italian writes Area as English does
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceClient",
        "panel.health.colArea",
        "panel.health.area",
        "panel.health.sectionDatabase",
        "panel.settings.agentcliAzureEndpoint",  # Italian uses the English word, as does Azure in Italian.
        "panel.wizard.oauthClaudeCodeTitle",  # "In Claude Code", the same preposition in Italian plus a product name
        "panel.settings.agentcliRegionAu",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionCa",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionIn",  # Region name or label spelled the same as English in this language.
        "panel.changes.typeArea",  # "Area", Home Assistant's Italian term
        "panel.wizard.stepProvider",  # "Provider", the Italian UI term
        "panel.settings.colAccount",  # "Account"
        "panel.settings.colProvider",  # "Provider"
        "panel.health.placesColProvider",  # "Provider"
        "panel.settings.privacySection",  # "Privacy"
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.conversations.providerLabel",  # Shared technical term or cognate.
        "voice.companion_group_targets",  # "in" and the placeholder order are shared grammar.
        # Italian shares these with English as loanwords, HA terms, product
        # names, and bare separator/template fragments. Each is a genuine
        # cognate or machine value, not an untranslated sentence.
        "panel.agentchat.approvalReason",      # " - {reason}", a bare separator fragment
        "panel.agentchat.levelMax",            # "Max", the standard Italian abbreviation
        "panel.agentchat.title",               # "Agent Chat", a product name
        "panel.agentchat.toolResult",          # "<code>{name}</code>: {summary}", no prose to translate
        "panel.approvalSummary.named.kind.script",  # "script", the invariant HA entity type
        "panel.approvals.energyGas",           # "Gas"
        "panel.caps.cap_backup.label",         # "Backup"
        "panel.changes.typeFile",              # "File", the same word in Italian
        "panel.changes.typeScript",            # "Script"
        "panel.common.no",                       # "No", the boolean answer
        "panel.rules.levelArea",           # "Area"
        "panel.selectBy.area",                 # "Area"
        "panel.settings.agentcliCard",         # "Agent Chat", a product name
        "panel.settings.languageAuto",         # "Auto", HA Italian's own label
        "panel.settings.providerOllamaCloud",  # "Ollama (cloud)", "cloud" is a cognate
        "panel.settings.themeAuto",            # "Auto"
        "panel.shell.agentChat",               # "Agent Chat", a product name
        "panel.accessKeys.cardPersona",            # "Persona"
        "panel.wizard.stepPersona",            # "Persona"
        "panel.wizard.stepTest",               # "Test"
    }),
    "ja": frozenset({
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
    "ko": frozenset({
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
    "nb": frozenset({
        "panel.health.evidenceDatabaseMegabytes",  # "Database (MB)", the same word in this language
        "panel.health.kindApp",  # "App", the Kind filter's name in this language
        "panel.health.kindBlueprint",  # "Blueprint", the Kind filter's name in this language
        "panel.health.kindScene",  # "Scene", the Kind filter's name in this language
        "panel.health.nameDatabase",  # "Database", the same word in this language
        "panel.health.nameDisk",  # "Disk", the same word in this language
        "panel.oauth.appName",  # "App", the same word in this language
        "panel.health.colApp",  # "App", as this language names an app
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.readingProblem",  # "Problem", Home Assistant's term for a problem sensor that is on
        "panel.health.replacementFor",  # the same word in this language
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceClient",
        "panel.health.colStatus",
        "panel.health.sectionDatabase",
        "panel.health.sectionSystem",
        "panel.settings.colorTheme.aubergine",  # "Aubergine", the color's own name in this language
        "entity.sensor.status.name",  # "Status", the same word in this language
        "panel.settings.agentcliRegionAu",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionCa",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionIn",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionJp",  # Region name or label spelled the same as English in this language.
        "panel.selectBy.menu",  # "Filter", the same word in this language
        # Bare templates and shared technical fragments with no prose to translate.
        "panel.accessKeys.secondsShort",  # "{n}s", the seconds unit is "s" in Norwegian
        "panel.agentchat.approvalReason",  # " - {reason}", a bare separator fragment
        "panel.agentchat.toolResult",  # "<code>{name}</code>: {summary}", no prose to translate
        # Product and feature names kept in English, as the localized READMEs do.
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
        # Norwegian Bokmal spells or borrows these exactly as English does. Each
        # is the word a Norwegian reader sees, not an untranslated sentence.
        "panel.accessKeys.cardPersona",  # "Persona"
        "panel.accessKeys.colStatus",  # "Status"
        "panel.agentchat.levelMinimal",  # "Minimal"
        "panel.agentchat.resultOk",  # "ok"
        "panel.agentchat.send",  # "Send", the Norwegian imperative
        "panel.approvalSummary.named.kind.scene",  # "scene", the HA entity type
        "panel.approvals.metaStatus",  # "Status"
        "panel.changes.colType",  # "Type"
        "panel.changes.typeScene",  # "Scene"
        "panel.common.diff",  # "Diff"
        "panel.perms.colType",  # "Type"
        "panel.settings.agentcliRegion",  # "Region"
        "panel.settings.agentcliRegionGlobal",  # "Global"
        "panel.wizard.agentTablist",  # "Agent"
        "panel.wizard.stepPersona",  # "Persona"
        "panel.wizard.stepTest",  # "Test"
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
    }),
    "nl": frozenset({
        "panel.health.evidenceDatabaseMegabytes",  # "Database (MB)", the same word in this language
        "panel.health.usedByDashboards",  # "Dashboards", as this language names them
        "panel.health.usedByScripts",  # "Scripts", as this language names them
        "panel.health.kindApp",  # "App", the Kind filter's name in this language
        "panel.health.kindDashboard",  # "Dashboard", the Kind filter's name in this language
        "panel.health.kindHelper",  # "Helper", the Kind filter's name in this language
        "panel.health.kindScript",  # "Script", the Kind filter's name in this language
        "panel.health.colTemplate",  # "Template", the same word in this language
        "panel.health.evidenceTemplateSpots",  # "Templates", the same word in this language
        "panel.conversations.execution",  # "Tools: {outcome}", the same word in this language
        "panel.conversations.prompt",  # "Prompt", the same word in this language
        "panel.health.nameDatabase",  # "Database", the same word in this language
        "panel.health.nameProcessor",  # "Processor", the same word in this language
        "panel.health.colApp",  # "App", as this language names an app
        "panel.health.colProcessor",  # "Processor (%)", the same word in this language
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.excludeKindLabel",  # Dutch uses Label, Home Assistant's own Dutch term
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.sectionApps",  # "Apps", Home Assistant's Dutch term
        "panel.health.evidenceClient",
        "panel.health.evidenceRestarts",
        "panel.health.setModel",
        "panel.health.colStatus",
        "panel.health.excludeLabels",
        "panel.health.sectionUpdates",
        "panel.health.sectionDatabase",
        "panel.approvals.previewKindScript",  # "Scripts ({count})", Home Assistant's Dutch term
        "panel.approvals.previewKindDashboard",  # "Dashboards ({count})", Home Assistant's Dutch term
        "panel.approvals.previewPathBadge",  # "badge {number}", Home Assistant's Dutch term
        "panel.wizard.oauthClaudeCodeTitle",  # "In Claude Code", the same preposition in Dutch plus a product name
        "panel.common.codeBlock",  # "Code", the same word in Dutch
        "panel.settings.colorTheme.aubergine",  # "Aubergine", the color's own name in this language
        "entity.sensor.status.name",  # "Status", the same word in this language
        "panel.settings.agentcliRegionCa",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionIn",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliRegionJp",  # Region name or label spelled the same as English in this language.
        "panel.approvals.previewRoleTrigger",  # "trigger", Home Assistant's Dutch term
        "panel.selectBy.menu",  # "Filter", the same word in this language
        "panel.changes.colName",               # "Item", the Dutch loanword
        "panel.settings.colAccount",  # "Account"
        "panel.settings.colProvider",  # "Provider"
        "panel.health.placesColProvider",  # "Provider"
        "panel.settings.privacySection",  # "Privacy"
        "panel.changes.typeLabel",  # "Label"
        "panel.shell.help",  # "Help", the usual Dutch interface term
        "panel.logs.filters",  # "Filters", also Dutch
        "panel.logs.filtersCount",  # "Filters ({count})", also Dutch
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliRegionChina",  # Region name or label spelled the same as English in this language.
        "panel.settings.agentcliZaiChina",  # Region name or label spelled the same as English in this language.
        "panel.conversations.providerLabel",  # Shared technical term or cognate.
        "panel.conversations.modelLabel",  # Shared technical term or cognate.
        "voice.companion_group_targets",  # "in" and the placeholder order are shared grammar.
        # Dutch keeps these as shared loanwords, technical terms, HA concepts,
        # units, and bare separator/template fragments. Each is a genuine
        # cognate or machine value, not an untranslated sentence.
        "panel.agentchat.approvalReason",      # " - {reason}", a bare separator fragment
        "panel.agentchat.levelMax",            # "Max"
        "panel.agentchat.model",               # "Model"
        "panel.agentchat.resultOk",            # "ok"
        "panel.agentchat.title",               # "Agent Chat", a product name
        "panel.agentchat.toolResult",          # "<code>{name}</code>: {summary}", no prose to translate
        "panel.agentchat.usageContext",        # " · context {tokens}", "context" is a cognate
        "panel.approvalSummary.named.kind.helper",  # "helper"
        "panel.approvalSummary.named.kind.script",  # "script"
        "panel.approvals.energyGas",           # "Gas"
        "panel.approvals.energyWater",         # "Water"
        "panel.approvals.metaStatus",          # "Status"
        "panel.approvals.metaTool",            # "Tool"
        "panel.audit.resourcePlaceholder",     # "Resource..."
        "panel.audit.rowPayload",              # "Payload"
        "panel.audit.rowResource",             # "Resource"
        "panel.changes.colType",               # "Type"
        "panel.changes.typeBlueprint",         # "Blueprint"
        "panel.changes.typeDashboard",         # "Dashboard"
        "panel.changes.typeHelper",            # "Helper"
        "panel.changes.typeScript",            # "Script"
        "panel.common.diff",                   # "Diff"
        "panel.perms.colType",                 # "Type"
        "panel.selectBy.label",                # "Label"
        "panel.settings.agentcliCard",         # "Agent Chat", a product name
        "panel.settings.languageAuto",         # "Auto"
        "panel.settings.model",                # "Model"
        "panel.settings.providerOllamaCloud",  # "Ollama (cloud)", "cloud" is a cognate
        "panel.shell.agentChat",               # "Agent Chat", a product name
        "panel.accessKeys.cardPersona",            # "Persona"
        "panel.accessKeys.colStatus",              # "Status"
        "panel.accessKeys.secondsShort",           # "{n}s", the seconds unit is "s" in Dutch
        "panel.version.size.was",              # "{size} (was {before})", "was" is a cognate
        "panel.wizard.agentTablist",           # "Agent"
        "panel.wizard.stepPersona",            # "Persona"
        "panel.wizard.stepProvider",           # "Provider"
        "panel.wizard.stepTest",               # "Test"
    }),
    "pl": frozenset({
        "panel.health.kindDashboard",  # "Dashboard", the Kind filter's name in this language
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.readingProblem",  # "Problem", Home Assistant's term for a problem sensor that is on
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.setModel",
        "panel.health.colStatus",
        "panel.health.sectionSystem",
        "entity.sensor.status.name",  # "Status", the same word in this language
        "panel.settings.agentcliRegionAu",  # Region name or label spelled the same as English in this language.
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
        "panel.settings.agentcliRegion",  # Region name or label spelled the same as English in this language.
        "panel.conversations.modelLabel",  # Shared technical term or cognate.
        # Polish keeps these as shared loanwords, technical terms, and bare
        # separator/template fragments. Each is a genuine cognate or machine
        # value, not an untranslated sentence.
        "panel.agentchat.approvalReason",      # " - {reason}", a bare separator fragment
        "panel.agentchat.model",               # "Model"
        "panel.agentchat.resultOk",            # "ok"
        "panel.agentchat.toolResult",          # "<code>{name}</code>: {summary}", no prose to translate
        "panel.approvals.metaStatus",          # "Status"
        "panel.common.diff",                   # "Diff"
        "panel.settings.languageAuto",         # "Auto"
        "panel.settings.model",                # "Model"
        "panel.settings.themeAuto",            # "Auto"
        "panel.accessKeys.cardPersona",            # "Persona"
        "panel.accessKeys.colStatus",              # "Status"
        "panel.wizard.agentTablist",           # "Agent"
        "panel.wizard.stepPersona",            # "Persona"
        "panel.wizard.stepTest",               # "Test"
    }),
    "ru": frozenset({
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
        # A bare separator fragment and a code-span-plus-colon template carry no
        # translatable prose; Russian keeps the same separator and colon.
        "panel.agentchat.approvalReason",  # " - {reason}"
        "panel.agentchat.toolResult",      # "<code>{name}</code>: {summary}"
    }),
    "sv": frozenset({
        "panel.health.kindApp",  # "App", the Kind filter's name in this language
        "panel.health.kindIntegration",  # "Integration", the Kind filter's name in this language
        "panel.health.nameDisk",  # "Disk", the same word in this language
        "panel.health.nameProcessor",  # "Processor", the same word in this language
        "panel.health.colApp",  # "App", as this language names an app
        "panel.health.colProcessor",  # "Processor (%)", the same word in this language
        "panel.health.readingOk",  # "OK", a problem sensor's clear state as Home Assistant writes it here
        "panel.health.readingProblem",  # "Problem", Home Assistant's term for a problem sensor that is on
        "panel.health.evidenceIntegrationEntry",  # "Integration", as Swedish writes it
        "panel.health.excludeKindIntegration",  # Swedish writes Integration as English does
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceClient",
        "panel.health.colStatus",
        "panel.health.sectionSystem",
        "panel.settings.colorTheme.aubergine",  # "Aubergine", the color's own name in this language
        "entity.sensor.status.name",  # "Status", the same word in this language
        "panel.settings.agentcliRegionJp",  # Region name or label spelled the same as English in this language.
        "panel.selectBy.menu",  # "Filter", the same word in this language
        "panel.guide.title",  # "Guide", the same word in this language
        # Bare templates and shared technical fragments with no prose to translate.
        "panel.accessKeys.secondsShort",  # "{n}s", the seconds unit is "s" in Swedish
        "panel.agentchat.approvalReason",  # " - {reason}", a bare separator fragment
        "panel.agentchat.toolResult",  # "<code>{name}</code>: {summary}", no prose to translate
        # Product and feature names kept in English, as the localized READMEs do.
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        # Swedish spells or borrows these exactly as English does. Each is the
        # word a Swedish reader sees, not an untranslated sentence.
        "panel.accessKeys.cardPersona",  # "Persona"
        "panel.accessKeys.colStatus",  # "Status"
        "panel.agentchat.levelMax",  # "Max"
        "panel.agentchat.levelMinimal",  # "Minimal"
        "panel.agentchat.resultOk",  # "ok"
        "panel.approvals.energyGas",  # "Gas"
        "panel.approvals.metaStatus",  # "Status"
        "panel.changes.typeBlueprint",  # "Blueprint", Home Assistant's own Swedish term
        "panel.common.diff",  # "Diff"
        "panel.selectBy.integration",  # "Integration"
        "panel.rules.levelIntegration",  # "Integration"
        "panel.settings.agentcliRegion",  # "Region"
        "panel.settings.agentcliRegionGlobal",  # "Global"
        "panel.wizard.agentTablist",  # "Agent"
        "panel.wizard.stepPersona",  # "Persona"
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        "panel.conversations.prompt",  # "Prompt", the established loanword
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
    "zh-Hans": frozenset({
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
    "zh-Hant": frozenset({
        "panel.health.evidenceNak",  # "NAK", the Z-Wave statistic name Home Assistant keeps
        "panel.health.evidenceCan",  # "CAN", the Z-Wave statistic name Home Assistant keeps
        "panel.agentchat.title",  # "Agent Chat", a Phoenix product name
        # Product names kept in English, as the localized READMEs do.
        "panel.conversations.source.agentcli",  # "Agent Chat", a Phoenix product name
        "panel.conversations.source.home_companion",  # "Home Companion", a Phoenix product name
        "panel.personas.home_companion.label",  # "Home Companion"
        "panel.settings.agentcliCard",  # "Agent Chat", a Phoenix product name
        "panel.shell.agentChat",  # "Agent Chat", a Phoenix product name
    }),
}

# Keys whose leading or trailing ASCII space is allowed to disappear, because
# the punctuation it spaces gets replaced by a full-width or ideographic form
# that carries its own spacing. Everywhere else that whitespace is load-bearing
# glue between fragments and losing it is a real defect.
WHITESPACE_EXEMPT = frozenset({
    "panel.common.listSeparator",   # ", " becomes the ideographic comma
    "panel.common.sentenceSeparator",   # " " disappears after a full-width full stop
    "panel.agentchat.approvalReason",  # leading " - " becomes a full-width comma
    # Appended after a sentence: English needs the separating space, Chinese
    # does not, because the preceding full stop is already full-width.
})

# The house style forbids these everywhere, catalog values included. The
# ideographic characters that look similar in Chinese text are different code
# points and are fine.
FORBIDDEN = re.compile(r"[—–→]|->|<-|=>|[\U0001F300-\U0001FAFF☀-➿]")

# Korean separates sentences with a space after the full stop, as English does;
# a full stop running straight into the next Hangul word is a joining defect.
KOREAN_RUN_ON = re.compile(r"[.!?][\uac00-\ud7af]")

TAG = re.compile(r"<(/?)(\w+)>")
CODE_SPAN = re.compile(r"<code>(.*?)</code>", re.DOTALL)

# Machine-readable content a reader must be able to type, search for, or find
# on disk. Bare words stay out because a translated UI label can legitimately
# replace one. Files come first so `tool_policy.json` is not split into a
# snake_case token plus an extension. Absolute paths require more than one
# segment, which keeps prose units such as `/min` out; relative directories are
# recognized by their trailing slash.
FILE_PATTERN = r"[A-Za-z0-9_.~*/-]+\.(?:yaml|yml|json|py|md|txt)"
TECH_LITERAL = re.compile(
    rf"(?:"
    rf"{FILE_PATTERN}"
    r"|[a-z][a-z0-9]*(?:_[a-z0-9]+)+"
    r"|[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+"
    r"|(?<![\w.])[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+(?![\w])"
    r"|[a-z][a-z0-9+.-]*://[^\s<]*"
    r"|(?<!\w)~?/[^\s<]+/[^\s<]*"
    r"|(?<![\w/])[A-Za-z_.-][A-Za-z0-9_.-]*/(?![A-Za-z0-9/])"
    r")"
)
FILE = re.compile(FILE_PATTERN)
NUMBER = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,\u00a0\u202f ]\d+)*")
NUMBER_SEPARATOR = re.compile(r"[.,\u00a0\u202f ]")
PERCENT = re.compile(r"(?<![A-Za-z0-9])(\d+)\s?[%％]")
MAGNITUDE = re.compile(r"(?<![A-Za-z0-9])(\d+)([KMGT])(?![A-Za-z])")
STORAGE_UNIT = re.compile(r"(?<![A-Za-z0-9])(\d+)\s*([KMGT]B)(?![A-Za-z])", re.I)
COMPARISON = re.compile(r"([A-Za-z_]\w*)\s*([<>]=?)\s*(\d+)")
ORDERED_PAIR = re.compile(
    rf"({NUMBER.pattern})\s*([-\u2010-\u2015:\uff1a])\s*({NUMBER.pattern})(?![A-Za-z0-9])"
)
SENTENCE_PUNCTUATION = ".,;:!?)]}\"'\u00bb\u201d"
PROSE_ABBREVIATIONS = frozenset({"e.g", "i.e"})


def _canonical_number(token: str) -> tuple[str, ...]:
    """Normalize locale punctuation without flattening decimals or versions."""
    groups = NUMBER_SEPARATOR.split(token)
    if (
        len(groups) > 1
        and len(groups[0]) <= 3
        and all(len(group) == 3 for group in groups[1:])
    ):
        return ("".join(groups),)
    return tuple(groups)


def _numbers(value: str) -> Counter[tuple[str, ...]]:
    """Numeric claims as a multiset, so dropped duplicates remain visible."""
    return Counter(_canonical_number(token) for token in NUMBER.findall(value))


def _literal_counts(value: str) -> Counter[str]:
    """Conservative machine-readable tokens with sentence punctuation removed."""
    tokens: list[str] = []
    for match in TECH_LITERAL.findall(value):
        token = match if match.endswith("...") else match.rstrip(SENTENCE_PUNCTUATION)
        if token and token not in PROSE_ABBREVIATIONS:
            tokens.append(token)
    return Counter(tokens)


def _ordered_pairs(value: str) -> set[tuple[tuple[str, ...], tuple[str, ...]]]:
    """Ordered numeric pairs, independent of dash or colon punctuation."""
    return {
        (_canonical_number(low), _canonical_number(high))
        for low, _, high in ORDERED_PAIR.findall(value)
    }


def machine_parity_problems(source: str, value: str) -> list[str]:
    """Language-independent contradictions between English and a translation."""
    problems: list[str] = []
    source_numbers, value_numbers = _numbers(source), _numbers(value)
    lost_numbers = source_numbers - value_numbers
    added_numbers = value_numbers - source_numbers
    if lost_numbers:
        problems.append(f"numbers lost {sorted('.'.join(n) for n in lost_numbers.elements())}")
    if added_numbers:
        problems.append(f"numbers added {sorted('.'.join(n) for n in added_numbers.elements())}")

    source_literals, value_literals = _literal_counts(source), _literal_counts(value)
    lost_literals = source_literals - value_literals
    added_literals = value_literals - source_literals
    if lost_literals:
        problems.append(f"technical content dropped {sorted(lost_literals.elements())}")
    if added_literals:
        problems.append(f"technical content invented {sorted(added_literals.elements())}")

    for digits in PERCENT.findall(source):
        if not re.search(rf"(?<![A-Za-z0-9]){re.escape(digits)}\s?[%％]", value):
            problems.append(f"percentage sign dropped from {digits}%")
    for digits, suffix in MAGNITUDE.findall(source):
        attached = {
            match.group(1).upper()
            for match in re.finditer(
                rf"(?<![A-Za-z0-9]){re.escape(digits)}([A-Za-z]+)", value
            )
        }
        if attached and suffix.upper() not in attached:
            problems.append(f"magnitude changed from {digits}{suffix}")
    for digits, unit in STORAGE_UNIT.findall(source):
        attached = {
            match.group(1).upper()
            for match in re.finditer(
                rf"(?<![A-Za-z0-9]){re.escape(digits)}\s*([KMGT]B)(?![A-Za-z])",
                value,
                re.I,
            )
        }
        # A spelled-out localized unit is valid. Only contradict an English
        # abbreviation when the translation also chose an abbreviation.
        if attached and unit.upper() not in attached:
            problems.append(f"storage unit changed from {digits} {unit.upper()}")
    for name, operator, digits in COMPARISON.findall(source):
        if not re.search(
            rf"(?<!\w){re.escape(name)}\s*{re.escape(operator)}\s*{re.escape(digits)}(?!\d)",
            value,
        ):
            problems.append(f"comparison changed from {name} {operator} {digits}")

    translated_pairs = _ordered_pairs(value)
    for low, separator, high in ORDERED_PAIR.findall(source):
        pair = (_canonical_number(low), _canonical_number(high))
        if pair[::-1] in translated_pairs and pair not in translated_pairs:
            joiner = ":" if separator in ":\uff1a" else "-"
            problems.append(f"ordered pair reversed from {low}{joiner}{high}")
    return problems


def exception_manifest_problems(
    en_flat: dict[str, str],
    locale_flats: list[dict[str, str]],
    locales_by_language: dict[str, dict[str, str]],
) -> list[str]:
    """Exception-manifest entries that reference a missing key or that no locale uses."""
    problems: list[str] = []
    for key in sorted(KEEP_ENGLISH_KEYS):
        if key not in en_flat:
            problems.append(f"KEEP_ENGLISH references missing key {key}")
    for key, literals in sorted(LITERALS.items()):
        if key not in en_flat:
            problems.append(f"LITERALS references missing key {key}")
            continue
        for literal in literals:
            if literal not in en_flat[key]:
                problems.append(f"LITERALS {key} references absent English literal {literal!r}")
    for key in sorted(ALLOW_IDENTICAL):
        if key not in en_flat:
            problems.append(f"ALLOW_IDENTICAL references missing key {key}")
        elif not any(
            key in locale and locale[key].strip() == en_flat[key].strip()
            for locale in locale_flats
        ):
            problems.append(f"ALLOW_IDENTICAL {key} is no longer used by any locale")
    for language, keys in sorted(ALLOW_IDENTICAL_BY_LANGUAGE.items()):
        locale = locales_by_language.get(language, {})
        for key in sorted(keys):
            if key not in en_flat:
                problems.append(f"ALLOW_IDENTICAL_BY_LANGUAGE[{language}] references missing key {key}")
            elif locale.get(key, "").strip() != en_flat[key].strip():
                problems.append(
                    f"ALLOW_IDENTICAL_BY_LANGUAGE[{language}] {key} is no longer used"
                )
    for key in sorted(WHITESPACE_EXEMPT):
        if key not in en_flat:
            problems.append(f"WHITESPACE_EXEMPT references missing key {key}")
        elif not any(
            key in locale
            and (
                locale[key].startswith(" ") != en_flat[key].startswith(" ")
                or locale[key].endswith(" ") != en_flat[key].endswith(" ")
            )
            for locale in locale_flats
        ):
            problems.append(f"WHITESPACE_EXEMPT {key} is no longer used by any locale")
    return problems


def flatten(node: object, prefix: str = "") -> dict[str, str]:
    """Dotted-key view of a catalog, matching how HA and the panel look keys up."""
    out: dict[str, str] = {}
    if isinstance(node, dict):
        for key, value in node.items():
            out.update(flatten(value, f"{prefix}{key}."))
    elif isinstance(node, str):
        out[prefix[:-1]] = node
    return out


def placeholders(value: str) -> set[str] | None:
    """The {name} set HA will compare, or None if the string will not parse."""
    try:
        return {f for _, f, _, _ in string.Formatter().parse(value) if f is not None}
    except ValueError:
        return None


def tag_shape(value: str) -> list[str]:
    """Ordered inline tags, so tRich renders the same structure in both languages."""
    return [f"{slash}{name}" for slash, name in TAG.findall(value)]


PLURAL_CATEGORIES = frozenset({"zero", "one", "two", "few", "many", "other"})


def plural_source(key: str, english: dict[str, str]) -> str | None:
    """English sibling contract for a locale-specific CLDR plural category."""
    base, separator, category = key.rpartition(".")
    if not separator or category not in PLURAL_CATEGORIES - {"one", "other"}:
        return None
    one = english.get(f"{base}.one")
    other = english.get(f"{base}.other")
    if one is None or other is None:
        return None
    # Extra categories are alternate forms of the same counted message. The
    # English `other` form is the fallback used by the frontend and therefore
    # the authoritative placeholder, tag, literal, and whitespace contract.
    return other


def check(language: str) -> int:
    english = load("en")
    if not any((d / f"{language}.json").exists() for d in (CATALOGS, TRANSLATIONS)):
        print(f"no {language}.json in {CATALOGS} or {TRANSLATIONS}")
        return 1
    other = load(language)
    # Named for the messages below, which point at a file the reader must open.
    # Phoenix's own sections are the bulk of every locale, so that half is the
    # useful thing to name when a problem is not section-specific.
    path = CATALOGS / f"{language}.json"

    problems: list[str] = []
    en_flat: dict[str, str] = {}
    for section in SECTIONS + KEEP_ENGLISH_SECTIONS:
        if section in GUIDE_SECTIONS and not has_own_guide_page(language, section):
            if section in other:
                problems.append(f"section '{section}' serves a Guide page {language} does not translate; remove it from {path.name}")
            continue
        en_flat.update(flatten(english.get(section, {}), f"{section}."))
    tr_flat: dict[str, str] = {}
    for section in other:
        tr_flat.update(flatten(other[section], f"{section}."))

    locale_flats = []
    locales_by_language: dict[str, dict[str, str]] = {}
    for shipped_language in languages():
        shipped = load(shipped_language)
        locale_flat: dict[str, str] = {}
        for section in shipped:
            locale_flat.update(flatten(shipped[section], f"{section}."))
        locale_flats.append(locale_flat)
        locales_by_language[shipped_language] = locale_flat
    # The manifests name keys of every section, the Guide-only ones included.
    en_all: dict[str, str] = {}
    for section in SECTIONS + KEEP_ENGLISH_SECTIONS:
        en_all.update(flatten(english.get(section, {}), f"{section}."))
    problems.extend(exception_manifest_problems(en_all, locale_flats, locales_by_language))

    allow_identical = ALLOW_IDENTICAL | ALLOW_IDENTICAL_BY_LANGUAGE.get(language, frozenset())

    for section in KEEP_ENGLISH_SECTIONS:
        if section in other:
            problems.append(
                f"section '{section}' must stay English; remove it from {path.name}"
            )

    # The source catalog is held to the same character rules as translations, so
    # English cannot grandfather a forbidden character.
    for key in sorted(en_flat):
        bad = set(FORBIDDEN.findall(en_flat[key]))
        if bad:
            problems.append(f"en.json {key}: contains {''.join(sorted(bad))!r} (forbidden in every catalog)")

    for key in sorted(tr_flat):
        value = tr_flat[key]
        source = en_flat.get(key)
        if source is None:
            source = plural_source(key, en_flat)
        if source is None:
            problems.append(f"{key}: not a key in en.json (typo, or a stale rename)")
            continue
        if key in KEEP_ENGLISH_KEYS:
            problems.append(f"{key}: deliberately stays English; remove it")
            continue

        if key in MNEMONICS and not value.startswith(MNEMONICS[key]):
            problems.append(
                f"{key}: must start with the English mnemonic {MNEMONICS[key]!r}"
            )
        want, got = placeholders(source), placeholders(value)
        if got is None:
            problems.append(f"{key}: unbalanced brace, HA cannot parse it")
        elif want != got:
            problems.append(
                f"{key}: placeholders {sorted(got)} != English {sorted(want)}"
                " (HA drops this key silently)"
            )

        if tag_shape(source) != tag_shape(value):
            problems.append(
                f"{key}: inline tags {tag_shape(value)} != English {tag_shape(source)}"
            )

        for span in CODE_SPAN.findall(source):
            if span and "{" not in span and span not in value:
                problems.append(f"{key}: <code> payload {span!r} must pass through verbatim")

        for literal in LITERALS.get(key, ()):
            if literal not in value:
                problems.append(f"{key}: must contain {literal!r} verbatim")

        for problem in machine_parity_problems(source, value):
            problems.append(f"{key}: {problem}")

        bad = set(FORBIDDEN.findall(value))
        if bad:
            problems.append(
                f"{key}: contains {''.join(sorted(bad))!r}"
                " (forbidden dash, arrow, or emoji)"
            )

        if language == "ko" and KOREAN_RUN_ON.search(value):
            problems.append(f"{key}: a sentence runs into the next without a space")

        # An untranslated copy renders English inside a translated screen and is
        # invisible to every other check, since it is a perfectly valid string.
        if key not in allow_identical and value.strip() == source.strip() and any(
            ch.isalpha() and ch.isascii() for ch in source
        ):
            problems.append(f"{key}: identical to English (untranslated, or add it to ALLOW_IDENTICAL)")

        if key not in WHITESPACE_EXEMPT and (
            source.startswith(" ") != value.startswith(" ")
            or source.endswith(" ") != value.endswith(" ")
        ):
            problems.append(f"{key}: leading/trailing space differs from English (it is load-bearing)")

    translatable = {k for k in en_flat if k not in KEEP_ENGLISH_KEYS}
    translatable = {k for k in translatable if not k.startswith(KEEP_ENGLISH_SECTIONS)}
    done = translatable & set(tr_flat)
    print(f"{language}: {len(done)}/{len(translatable)} translatable keys covered")

    # An untranslated key is not a crash, it just silently renders English in the
    # middle of a translated screen, so nothing else will ever report it. Phoenix
    # is multilingual from here on: a new English string is only finished once
    # every locale has it, or the key is in KEEP_ENGLISH with a reason.
    for key in sorted(translatable - set(tr_flat)):
        problems.append(f"{key}: missing from {path.name} (translate it, or add it to KEEP_ENGLISH)")
    by_section: dict[str, list[int]] = {}
    for key in sorted(translatable):
        top = key.split(".")[1] if key.startswith("panel.") else key.split(".")[0]
        counts = by_section.setdefault(top, [0, 0])
        counts[1] += 1
        if key in tr_flat:
            counts[0] += 1
    for top, (have, total) in sorted(by_section.items(), key=lambda kv: -kv[1][1]):
        flag = "" if have == total else "  <-- incomplete"
        print(f"  {have:5d}/{total:<5d} {top}{flag}")

    if problems:
        print(f"\n{len(problems)} problem(s):")
        for problem in problems:
            print(f"  {problem}")
        return 1
    print("\nno problems")
    return 0


def consistency_report(language: str) -> int:
    """List English values that one locale translates in more than one way.

    Advisory, never a failure: a different translation is sometimes right (a
    plural filter beside a singular status, a noun beside a verb). The
    terminology policy asks for one target term per concept, so review each
    group and either align it or confirm the difference is deliberate.
    """
    en_flat = flatten(load("en"))
    other = flatten(load(language))
    groups: dict[str, dict[str, list[str]]] = {}
    for key, source in en_flat.items():
        value = other.get(key)
        if value is not None and key not in KEEP_ENGLISH_KEYS:
            groups.setdefault(source, {}).setdefault(value, []).append(key)
    split = {source: variants for source, variants in groups.items() if len(variants) > 1}
    for source, variants in sorted(split.items(), key=lambda item: (len(item[0]), item[0])):
        print(f"{source!r}")
        for value, keys in variants.items():
            print(f"    {value!r}: {', '.join(keys)}")
    print(f"\n{len(split)} English value(s) translated more than one way in {language}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--consistency":
        sys.exit(consistency_report(sys.argv[2]))
    sys.exit(check(sys.argv[1] if len(sys.argv) > 1 else "zh-Hans"))
