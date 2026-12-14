"""Include-graph-aware YAML reading and surgical editing for the authoring tools.

HA's loader resolves !include eagerly and !secret to plaintext, so load-then-dump would
flatten includes and can leak secrets. Phoenix's own loader and dumper keep such tags opaque,
a resolver follows configuration.yaml with realpath containment, and edits splice only the
located lines after verifying the result entry by entry.

Writes reach only HA's own editor files and entries that editor would change, unless the
edition's authoring hook (EDITION.authoring) admits a hand-written one. The perform_* and
read_entry wrappers run in an executor under the per-domain lock.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import threading
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import yaml

from homeassistant.util.file import WriteError, write_utf8_file_atomic

from .catalog_text import review_text
from .helpers import content_hash
from .const import MAX_FILE_BYTES, YAML_MAX_DEPTH, YAML_MAX_EXPANDED_NODES
from .edition import EDITION

# Home Assistant's atomic writer raises its own WriteError in place of the OSError behind it.
FILE_WRITE_ERRORS = (OSError, WriteError)
CONFIGURATION_YAML = "configuration.yaml"
SECRETS_YAML = "secrets.yaml"
MAX_INCLUDE_DEPTH = 8

INCLUDE_TAGS = frozenset({
    "!include",
    "!include_dir_list",
    "!include_dir_merge_list",
    "!include_dir_named",
    "!include_dir_merge_named",
})
OPAQUE_TAGS = INCLUDE_TAGS | frozenset({"!secret", "!env_var", "!input"})

# Home Assistant's own editor files: the only files the write paths change, and
# read_entry's fallback when configuration.yaml is missing or unparseable.
DEFAULT_FILES = {
    "automation": "automations.yaml",
    "script": "scripts.yaml",
    "scene": "scenes.yaml",
}

# automations.yaml / scenes.yaml are lists of dicts keyed by an "id" field;
# scripts.yaml, legacy YAML groups and alerts are mappings keyed by object id. Every
# domain after scene is read-only here: the relationship scanner and Health follow them,
# while authoring tools still call this module only with automation/script/scene.
_DOMAIN_SHAPES = {
    "automation": "list",
    "scene": "list",
    "script": "named",
    "group": "named",
    "alert": "named",
    # Platform lists and helper domains whose entries name the entities they read.
    **dict.fromkeys(("sensor", "binary_sensor", "climate", "light", "switch", "fan", "cover", "lock",
                     "media_player", "event", "valve", "generic_hygrostat", "template"), "list"),
    "utility_meter": "named",
    "compensation": "named",
}

# The leaf each domain uses in HA's default layout. read_all_entries falls back to
# it when configuration.yaml itself cannot be parsed, matching OpResult.fallback
# on the write side.
_LEGACY_LEAF = {
    "automation": "automations.yaml",
    "script": "scripts.yaml",
    "scene": "scenes.yaml",
    "group": "groups.yaml",
}

_LIST_FLAVORS = frozenset({"!include", "!include_dir_list", "!include_dir_merge_list"})
_NAMED_FLAVORS = frozenset({"!include", "!include_dir_named", "!include_dir_merge_named"})

# Refusal / error message templates. The scene executor pre-checks existence and
# uses its own wording for missing and out-of-scope scenes (no existence oracle).
MSG_INCLUDE_REFUSAL = (
    "{name} uses !include directives. Phoenix MCP cannot safely edit it "
    "without destroying the include structure."
)
MSG_DUPLICATE = (
    "{domain} id '{entry_id}' appears in more than one included file ({files}). "
    "Resolve the duplicate before editing through Phoenix MCP."
)
MSG_AMBIGUOUS = (
    "{domain} '{entry_id}' was not found in the {domain} include files. It may be "
    "defined in a package or inline in configuration.yaml, which this tool does not change."
)
MSG_CREATE_UNPROVABLE = (
    "Phoenix MCP cannot confirm that {domain} id '{entry_id}' is unused, because {domain} "
    "may also be defined in a package or inline in configuration.yaml. Omit the id to have "
    "an unused one generated."
)
MSG_CREATE_NO_ROUTE = (
    "configuration.yaml does not load {editor}, Home Assistant's {domain} editor file, "
    "so Phoenix MCP has nowhere to create it. Create it in your own YAML instead."
)
# The error kind an edition's authoring hook gives a hand-written change it admits only after a
# person reviews it. The tools send such a change for approval; any other write path refuses it.
HAND_WRITTEN_REVIEW = "needs_review"
MSG_HAND_WRITTEN = (
    "This {domain} is defined in hand-written YAML ({name}). Phoenix MCP changes only "
    "{domain}s in Home Assistant's editor file, {editor}; edit this one in its file."
)
MSG_SHAPE_MISMATCH = (
    "configuration.yaml routes {domain} through {tag}, "
    "which Phoenix MCP cannot edit for this domain."
)
MSG_OUTSIDE_CONFIG = (
    "configuration.yaml routes {domain} outside the Home Assistant "
    "configuration directory."
)
MSG_PACKAGE_DUPLICATE = (
    "{domain} id '{entry_id}' is already defined in package '{package}' ({file}). Choose "
    "another id{hint}."
)
MSG_SECRETS = (
    "configuration.yaml routes {domain} to secrets.yaml, which Phoenix MCP never reads."
)
MSG_EXPECTED_HASH_STALE = (
    "This configuration changed since you last read it (expected_hash no "
    "longer matches). Re-read it and reapply your change."
)
MSG_CHANGED_SINCE_REVIEW = (
    "This configuration changed after the change was reviewed, so nothing was written. "
    "Read it again and ask again, so the current version is what gets reviewed."
)
MSG_UNBOUND_REVIEW = (
    "This approval was not bound to the content it reviewed, so nothing was written. "
    "Read the configuration again and ask again."
)
MSG_CHANGED_WHILE_WRITING = (
    "This configuration changed while it was being written, so nothing was written. "
    "Re-read it and reapply your change."
)
# What reviewed_hash binds for a target that did not exist; never a content_hash value.
REVIEWED_ABSENT = "absent"

# A content hash an entry must still have when it is written, with the refusal naming
# whose hash it was. A None hash is not checked.
HashCheck = tuple[str | None, str]

MSG_NOT_FOUND = {
    "automation": "No automation found with id '{entry_id}'.",
    "script": "No script found with id '{entry_id}'.",
    "scene": "No scene found with id '{entry_id}'.",
}


@dataclass(frozen=True)
class TaggedValue:
    """An unresolved HA custom-tag scalar, e.g. TaggedValue("!secret", "db_pass")."""

    tag: str
    value: str

    def __str__(self) -> str:
        return f"{self.tag} {self.value}".strip()


class PhoenixSafeLoader(yaml.SafeLoader):
    """SafeLoader keeping HA custom tags as opaque TaggedValue scalars.

    Bounded: file size, nesting depth and expanded node count are capped and alias
    cycles are refused, so a hostile document cannot exhaust memory or the stack.
    """

    allow_aliases = True

    def __init__(self, stream: Any) -> None:
        if isinstance(stream, str) and len(stream.encode("utf-8")) > MAX_FILE_BYTES:
            raise yaml.YAMLError("YAML exceeds the maximum file size.")
        self._compose_depth = 0
        self._node_costs: dict[int, tuple[int, int]] = {}
        super().__init__(stream)

    def fetch_flow_collection_start(self, access_key_class: Any) -> None:
        # The scanner can look ahead for a possible simple key before composing
        # the first node. Bound that lookahead too, using actual YAML tokens.
        if self.flow_level >= YAML_MAX_DEPTH:
            raise yaml.YAMLError("YAML nesting exceeds the maximum depth.")
        super().fetch_flow_collection_start(access_key_class)

    def compose_node(self, parent: Any, index: Any) -> Any:
        """Bound parsing and later tree walks without expanding alias graphs."""
        if self._compose_depth >= YAML_MAX_DEPTH:
            raise yaml.YAMLError("YAML nesting exceeds the maximum depth.")
        event = self.peek_event()
        alias = isinstance(event, yaml.events.AliasEvent)
        if not self.allow_aliases and (alias or getattr(event, "anchor", None)):
            raise yaml.YAMLError("YAML anchors and aliases are not supported in supplied content.")
        self._compose_depth += 1
        try:
            node = super().compose_node(parent, index)
        finally:
            self._compose_depth -= 1
        if alias:
            # An unfinished anchor is a cycle, not a reusable completed subtree.
            if id(node) not in self._node_costs:
                raise yaml.YAMLError("Recursive YAML aliases are not supported.")
        else:
            children = (
                [child for pair in node.value for child in pair]
                if isinstance(node, yaml.MappingNode) else
                node.value if isinstance(node, yaml.SequenceNode) else []
            )
            costs = [self._node_costs[id(child)] for child in children]
            self._node_costs[id(node)] = (
                1 + sum(size for size, _ in costs),
                1 + max((depth for _, depth in costs), default=0),
            )
        size, depth = self._node_costs[id(node)]
        if size > YAML_MAX_EXPANDED_NODES:
            raise yaml.YAMLError("YAML expansion exceeds the maximum node count.")
        if self._compose_depth + depth > YAML_MAX_DEPTH:
            raise yaml.YAMLError("YAML nesting exceeds the maximum depth.")
        return node


class PhoenixSafeDumper(yaml.SafeDumper):
    """SafeDumper re-emitting TaggedValue scalars with their original tag."""

    def choose_scalar_style(self) -> Any:
        # PyYAML only allows plain style for implicitly-tagged scalars, so an
        # explicit tag would emit as "!secret 'db_pass'". Hand-written HA config
        # uses the unquoted form; allow plain for Phoenix MCP's tags when the scalar
        # analysis permits it.
        style = super().choose_scalar_style()
        if (
            style == "'"
            and self.event.tag in OPAQUE_TAGS
            and not (self.simple_key_context and (self.analysis.empty or self.analysis.multiline))
            and (
                (self.flow_level and self.analysis.allow_flow_plain)
                or (not self.flow_level and self.analysis.allow_block_plain)
            )
        ):
            return ""
        return style

    def represent_mapping(self, tag: str, mapping: Any, flow_style: Any = None) -> Any:
        # A null mapping value is written as "key:", matching HA's own dumper.
        # Done on the node rather than on the rendered text, where the same
        # characters can sit inside a multi-line string.
        node = super().represent_mapping(tag, mapping, flow_style)
        for _key, value in node.value:
            if isinstance(value, yaml.ScalarNode) and value.tag == "tag:yaml.org,2002:null":
                value.value = ""
        return node


def _make_tag_constructor(tag: str) -> Callable[[yaml.SafeLoader, yaml.nodes.Node], TaggedValue]:
    def _construct(loader: yaml.SafeLoader, node: yaml.nodes.Node) -> TaggedValue:
        return TaggedValue(tag, loader.construct_scalar(node))

    return _construct


for _tag in sorted(OPAQUE_TAGS):
    PhoenixSafeLoader.add_constructor(_tag, _make_tag_constructor(_tag))

PhoenixSafeDumper.add_representer(
    TaggedValue,
    lambda dumper, data: dumper.represent_scalar(data.tag, data.value),
)


class PhoenixLenientLoader(PhoenixSafeLoader):
    """PhoenixSafeLoader that also tolerates unknown local tags.

    For whole-file reads and the protected-key comparison, where one custom tag must not make
    configuration.yaml unreadable; authoring keeps the strict loader. Unknown tags become
    TaggedValue.
    """


def _construct_unknown_tag(loader: yaml.SafeLoader, tag_suffix: str, node: yaml.nodes.Node) -> Any:
    if isinstance(node, yaml.nodes.ScalarNode):
        return TaggedValue(f"!{tag_suffix}", loader.construct_scalar(node))
    # Non-scalar custom tags (a tagged mapping or sequence) keep their structure;
    # the tag itself is dropped, which is fine for reading and comparison.
    if isinstance(node, yaml.nodes.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_mapping(node, deep=True)


PhoenixLenientLoader.add_multi_constructor("!", _construct_unknown_tag)


class PhoenixInputLoader(PhoenixLenientLoader):
    """Reject caller-supplied anchors before any construction or expansion."""

    allow_aliases = False


def is_secrets_file(path: str) -> bool:
    """Whether a path is, or links to, a secrets.yaml, by its folded name or by identity.

    A case-insensitive filesystem opens ſecrets.yaml as secrets.yaml, and str.lower() keeps the
    long s, so the name is compared after NFKC and casefold(), and the file itself against the
    secrets.yaml beside it. A failed comparison counts as a match.
    """
    real = os.path.realpath(path)
    if unicodedata.normalize("NFKC", os.path.basename(real)).casefold() == SECRETS_YAML:
        return True
    sibling = os.path.join(os.path.dirname(real), SECRETS_YAML)
    try:
        return os.path.exists(real) and os.path.exists(sibling) and os.path.samefile(real, sibling)
    except OSError:
        return True


class SecretsFileError(yaml.YAMLError):
    """Raised instead of reading secrets.yaml, whose values no read may return."""


class WriteAbandonedError(Exception):
    """Raised instead of replacing a file once the request that started the write gave up on it."""


# The abandon flag of the write job this worker thread runs, set by `_abandonable`.
_WRITE_JOB = threading.local()


@contextmanager
def _abandonable(abandoned: threading.Event | None) -> Iterator[None]:
    """Bind a write job's abandon flag to this worker thread for the length of the job."""
    previous = getattr(_WRITE_JOB, "abandoned", None)
    _WRITE_JOB.abandoned = abandoned
    try:
        yield
    finally:
        _WRITE_JOB.abandoned = previous


def _refuse_if_abandoned() -> None:
    """Raise WriteAbandonedError when this thread's write job was given up. Call just before a replace."""
    abandoned = getattr(_WRITE_JOB, "abandoned", None)
    if abandoned is not None and abandoned.is_set():
        raise WriteAbandonedError


def load_tagged(path: str) -> Any:
    """Parse a YAML file with the opaque-tag loader. Returns None for empty files.

    Refuses secrets.yaml, however it is reached, with SecretsFileError.
    """
    if is_secrets_file(path):
        raise SecretsFileError("secrets.yaml is never read.")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    try:
        return yaml.load(text, Loader=PhoenixSafeLoader)
    except (ValueError, KeyError, TypeError, OverflowError) as err:
        raise yaml.YAMLError(yaml_error_detail(err)) from err


class YamlParseError(Exception):
    """Raised when text handed to load_tagged_lenient is not valid YAML."""


# What loading can raise. A constructor raises ValueError for a date that does not exist or a
# scalar a tag cannot convert, and KeyError or TypeError for some explicit tags.
YAML_READ_ERRORS = (yaml.YAMLError, RecursionError, ValueError, KeyError, TypeError, OverflowError)

# PyYAML quotes the alias, anchor, tag or character it stopped at, and an unquoted credential
# parses as exactly those. Token names such as '<block end>' are its own words.
_QUOTED_SOURCE_RE = re.compile(r"""'(?!<)[^'\n]*'|"(?!<)[^"\n]*\"""")


def yaml_error_detail(err: BaseException) -> str:
    """Name a YAML failure and its position, without the source text PyYAML quotes.

    A quoted line or name from a configuration file can hold the credential a refusal is
    protecting, and so can the text of a conversion failure.
    """
    if isinstance(err, yaml.MarkedYAMLError):
        mark = err.problem_mark or err.context_mark
        where = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        problem = _QUOTED_SOURCE_RE.sub("(hidden)", err.problem or err.context or "invalid YAML")
        return f"{problem}{where}"
    if isinstance(err, yaml.reader.ReaderError):
        return "the text holds a character YAML does not allow"
    if isinstance(err, yaml.YAMLError):
        return str(err)
    if isinstance(err, RecursionError):
        return "the text is nested too deeply"
    return "a value cannot be read as the type YAML gives it"


def load_tagged_lenient(text: str, *, allow_aliases: bool = True) -> Any:
    """Parse YAML keeping known and unknown tags opaque; raise YamlParseError on bad syntax."""
    try:
        return yaml.load(text, Loader=PhoenixLenientLoader if allow_aliases else PhoenixInputLoader)
    except YAML_READ_ERRORS as err:
        raise YamlParseError(yaml_error_detail(err)) from err


def refuse_tags(text: str, allowed: frozenset[str]) -> None:
    """Raise YamlParseError unless every explicit local tag in caller text is in ``allowed``.

    Composes with the alias-refusing loader, so nothing is constructed or resolved. A tag
    outside PyYAML's safe schema and ``allowed`` (``!include``, ``!env_var``, ``!secret``,
    ``!include_dir_*``) reads the host when Home Assistant's own loader meets it.
    """
    try:
        root = yaml.compose(text, Loader=PhoenixInputLoader)
    except YAML_READ_ERRORS as err:
        raise YamlParseError(yaml_error_detail(err)) from err
    stack = [root] if root is not None else []
    while stack:
        node = stack.pop()
        if node.tag not in allowed and node.tag not in yaml.SafeLoader.yaml_constructors:
            names = ", ".join(sorted(allowed)) or "none"
            raise YamlParseError(f"the YAML tag {node.tag[:40]} is not allowed here (allowed: {names})")
        if isinstance(node, yaml.MappingNode):
            stack.extend(child for pair in node.value for child in pair)
        elif isinstance(node, yaml.SequenceNode):
            stack.extend(node.value)


def dump_tagged(data: Any) -> str:
    """Serialize with the tag-preserving dumper, style-matching HA's yaml.dump."""
    return yaml.dump(
        data,
        Dumper=PhoenixSafeDumper,
        default_flow_style=False,
        allow_unicode=True,
        sort_keys=False,
    )


def encode_tags(obj: Any) -> Any:
    """Recursively replace TaggedValue with its display string ("!secret name").

    Makes located configs JSON-safe for the version store and approval diffs.
    """
    if isinstance(obj, TaggedValue):
        return str(obj)
    if isinstance(obj, dict):
        return {encode_tags(k): encode_tags(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [encode_tags(v) for v in obj]
    return obj


def contains_include_tags(obj: Any) -> bool:
    """Whether an include-family TaggedValue appears anywhere in the structure."""
    if isinstance(obj, TaggedValue):
        return obj.tag in INCLUDE_TAGS
    if isinstance(obj, dict):
        return any(contains_include_tags(k) or contains_include_tags(v) for k, v in obj.items())
    if isinstance(obj, list):
        return any(contains_include_tags(v) for v in obj)
    return False


_TAG_STRING_RE = re.compile(
    r"^!(include(_dir_(merge_)?(list|named))?|secret|env_var|input)(\s|$)"
)


# Agent-facing refusal for a write whose config carries tag display strings.
# Turning them back into real tags is refused on purpose: an agent could then
# plant `!secret <name>` and have Home Assistant resolve a secret it cannot read.
TAG_STRING_REFUSAL = (
    "config contains YAML tag text such as \"!secret name\". Phoenix shows tags this way when "
    "reading but cannot write them; saved as text, the tag would be lost. Remove the tag, or "
    "edit this entry in Home Assistant instead. Nothing was written."
)


def contains_tag_strings(obj: Any) -> bool:
    """Return whether an encode_tags()-style tag string appears in the structure.

    Lets async_restore_version refuse a config whose YAML tags were flattened to strings.
    """
    if isinstance(obj, str):
        return bool(_TAG_STRING_RE.match(obj))
    if isinstance(obj, dict):
        return any(contains_tag_strings(k) or contains_tag_strings(v) for k, v in obj.items())
    if isinstance(obj, list):
        return any(contains_tag_strings(v) for v in obj)
    return False


# ---------------------------------------------------------------------------
# Layout resolution (configuration.yaml)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DomainTarget:
    """One include branch for a domain key in configuration.yaml."""

    flavor: str      # the include tag, e.g. "!include_dir_merge_list"
    path: str        # realpath of the included file or directory
    config_key: str  # the configuration.yaml key that carried it


@dataclass(frozen=True)
class DomainLayout:
    """Where configuration.yaml routes a domain's YAML config."""

    domain: str
    config_dir: str
    targets: tuple[DomainTarget, ...]
    has_inline: bool
    has_packages: bool
    error: str | None = None


def _resolve_include_path(containing_file: str, value: str, config_dir: str) -> str | None:
    """Resolve an include target relative to its containing file, contained to config_dir.

    An embedded NUL is refused here, as at every other jail: realpath raises on it
    rather than returning a path the containment check could refuse.
    """
    if "\x00" in value:
        return None
    candidate = os.path.realpath(os.path.join(os.path.dirname(containing_file), value))
    base = os.path.realpath(config_dir)
    if candidate == base or candidate.startswith(base + os.sep):
        return candidate
    return None


def resolve_domain_layout(config_dir: str, domain: str) -> DomainLayout | None:
    """Parse configuration.yaml and resolve the include branches for a domain.

    Labeled keys such as "automation manual" count. Returns None when the file is missing or
    unparseable, and a DomainLayout with error set when it cannot be resolved.
    """
    config_path = os.path.join(config_dir, CONFIGURATION_YAML)
    if not os.path.isfile(config_path):
        return None
    try:
        root = load_tagged(config_path)
    except Exception:  # unparseable root file, use legacy path
        return None
    if not isinstance(root, dict):
        return None

    has_inline = False
    has_packages = False
    targets: list[DomainTarget] = []
    error: str | None = None

    ha_conf = root.get("homeassistant")
    if isinstance(ha_conf, dict):
        has_packages = "packages" in ha_conf
    elif isinstance(ha_conf, TaggedValue):
        # The core config is itself included; Phoenix MCP cannot see whether it defines
        # packages, so assume it might (fail-closed on not-found lookups).
        has_packages = True

    shape = _DOMAIN_SHAPES[domain]
    allowed_flavors = _LIST_FLAVORS if shape == "list" else _NAMED_FLAVORS
    for key, value in root.items():
        if not isinstance(key, str):
            continue
        if key != domain and not key.startswith(domain + " "):
            continue
        if isinstance(value, TaggedValue) and value.tag in INCLUDE_TAGS:
            if value.tag not in allowed_flavors:
                error = error or MSG_SHAPE_MISMATCH.format(domain=domain, tag=value.tag)
                continue
            resolved = _resolve_include_path(config_path, value.value, config_dir)
            if resolved is None:
                error = error or MSG_OUTSIDE_CONFIG.format(domain=domain)
                continue
            if is_secrets_file(resolved):
                error = error or MSG_SECRETS.format(domain=domain)
                continue
            targets.append(DomainTarget(value.tag, resolved, key))
        elif isinstance(value, (list, dict)) and value:
            has_inline = True
        # None, empty containers, and plain scalars route nothing.

    return DomainLayout(
        domain=domain,
        config_dir=config_dir,
        targets=tuple(targets),
        has_inline=has_inline,
        has_packages=has_packages,
        error=error,
    )


def _iter_dir_files(directory: str) -> list[str]:
    """Enumerate a !include_dir_* directory as HA's loaders do.

    Mirrors annotatedyaml._find_files: recursive, *.yaml only, dot entries and secrets.yaml
    out.
    """
    found: list[str] = []
    for root_dir, dirs, files in os.walk(directory, topdown=True):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for basename in sorted(files):
            if basename.startswith("."):
                continue
            if not fnmatch.fnmatch(basename, "*.yaml"):
                continue
            if basename == SECRETS_YAML:
                continue
            found.append(os.path.join(root_dir, basename))
    return found


@dataclass(frozen=True)
class DomainEntries:
    """Every entry a domain defines, and every branch that could not be read.

    ``unreadable`` names what could not be read, so a domain routed some other way is not
    reported as holding no references.
    """

    entries: Any                # list for automation/scene, dict for script
    unreadable: tuple[str, ...]


_UNREADABLE = object()


def _load_branch(path: str, config_dir: str | None = None) -> Any:
    """Parse one leaf file; _UNREADABLE when missing, unparseable or secrets.yaml, None when empty.

    With config_dir, a file whose realpath leaves it is _UNREADABLE too: a symlinked leaf in
    an included directory can point anywhere.
    """
    if config_dir is not None:
        real, base = os.path.realpath(path), os.path.realpath(config_dir)
        if real != base and not real.startswith(base + os.sep):
            return _UNREADABLE
    try:
        # A pipe or device named like a YAML file would hold the reader forever.
        if os.path.exists(path) and not os.path.isfile(path):
            return _UNREADABLE
        return load_tagged(path)
    except (OSError, yaml.YAMLError):
        return _UNREADABLE


def read_all_entries(config_dir: str, domain: str) -> DomainEntries:
    """Read every entry a domain defines, following configuration.yaml's includes and packages.
    For reverse-reference walks; no source positions. Falls back to the default leaf when
    configuration.yaml is missing or unparseable. A branch or package that cannot be read is
    named, so the caller knows the answer is incomplete.
    """
    shape = _DOMAIN_SHAPES[domain]
    empty: Any = [] if shape == "list" else {}
    layout = resolve_domain_layout(config_dir, domain)
    if layout is None:
        if domain not in _LEGACY_LEAF:
            # No default file to fall back on: an unreadable configuration.yaml leaves the answer unknown.
            return DomainEntries(empty, (review_text("yamlGap.unreadable", file=CONFIGURATION_YAML),))
        legacy = os.path.join(config_dir, _LEGACY_LEAF[domain])
        loaded = _load_branch(legacy)
        return DomainEntries(loaded if isinstance(loaded, type(empty)) else empty, ())

    entries: Any = [] if shape == "list" else {}
    unreadable: list[str] = []

    if layout.error:
        unreadable.append(layout.error)
    if layout.has_packages:
        packaged, gaps = read_package_entries(config_dir, domain)
        unreadable.extend(gaps)
        for entry in packaged:
            if shape == "list":
                entries.append(entry.config)
            else:
                entries.update(entry.config)
    if layout.has_inline:
        # Readable, unlike the write path, which refuses inline as ambiguous.
        root = _load_branch(os.path.join(config_dir, CONFIGURATION_YAML))
        for key, value in (root if isinstance(root, dict) else {}).items():
            if not isinstance(key, str) or (key != domain and not key.startswith(domain + " ")):
                continue
            if shape == "list" and isinstance(value, list):
                entries.extend(value)
            elif shape == "named" and isinstance(value, dict):
                entries.update(value)

    for target in layout.targets:
        if target.flavor == "!include":
            loaded = _load_branch(target.path)
            if loaded is _UNREADABLE:
                unreadable.append(review_text("yamlGap.unreadable", file=os.path.basename(target.path)))
            elif shape == "list" and isinstance(loaded, list):
                entries.extend(loaded)
            elif shape == "named" and isinstance(loaded, dict):
                entries.update(loaded)
            continue
        if not os.path.isdir(target.path):
            unreadable.append(review_text("yamlGap.noFolder", name=target.config_key))
            continue
        for leaf in _iter_dir_files(target.path):
            loaded = _load_branch(leaf, config_dir)
            if loaded is _UNREADABLE:
                unreadable.append(review_text("yamlGap.unreadable", file=os.path.basename(leaf)))
                continue
            if loaded is None:
                continue
            # Each flavor packages its files differently: *_dir_list gives one
            # entry per file, *_dir_merge_list a list per file, *_dir_named keys
            # by filename, *_dir_merge_named a mapping per file.
            if target.flavor == "!include_dir_list":
                entries.append(loaded)
            elif target.flavor == "!include_dir_merge_list" and isinstance(loaded, list):
                entries.extend(loaded)
            elif target.flavor == "!include_dir_named":
                entries[os.path.splitext(os.path.basename(leaf))[0]] = loaded
            elif target.flavor == "!include_dir_merge_named" and isinstance(loaded, dict):
                entries.update(loaded)

    return DomainEntries(entries, tuple(unreadable))


# ---------------------------------------------------------------------------
# Packages (read only)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PackageEntry:
    """One entry a package defines: its package name, file relative to the config directory, config."""

    package: str
    file: str
    config: Any


def _is_domain_key(key: Any, domain: str) -> bool:
    """A configuration key for domain, labeled ("automation split") or not, as HA's domain_key reads it."""
    if not isinstance(key, str):
        return False
    name, _, label = key.partition(" ")
    return key == domain or (name == domain and bool(label.strip(" ")))


class _PackageWalker:
    """Follows include tags under homeassistant.packages without raising.

    Every file passes the realpath jail, the depth limit and the cycle guard, and secrets.yaml
    is never read. What cannot be read is named in ``unreadable``.
    """

    def __init__(self, config_dir: str) -> None:
        self.config_dir = config_dir
        self.base = os.path.realpath(config_dir)
        self.unreadable: list[str] = []

    def _name(self, path: str) -> str:
        return os.path.relpath(path, self.base) if path.startswith(self.base + os.sep) else os.path.basename(path)

    def load(self, path: str, chain: tuple[str, ...]) -> tuple[Any, str, tuple[str, ...]]:
        """(document, file it came from, chain) after any whole-file !include chain; _UNREADABLE on failure."""
        real = os.path.realpath(path)
        if real != self.base and not real.startswith(self.base + os.sep):
            self.unreadable.append(review_text("yamlGap.outside"))
            return _UNREADABLE, real, chain
        name = self._name(real)
        if is_secrets_file(real):
            self.unreadable.append(review_text("yamlGap.notRead", file=name))
            return _UNREADABLE, real, chain
        if real in chain:
            self.unreadable.append(review_text("yamlGap.cycle", file=name))
            return _UNREADABLE, real, chain
        if len(chain) >= MAX_INCLUDE_DEPTH:
            self.unreadable.append(review_text("yamlGap.tooDeep", file=name, levels=MAX_INCLUDE_DEPTH))
            return _UNREADABLE, real, chain
        doc = _load_branch(real)
        if doc is _UNREADABLE:
            self.unreadable.append(review_text("yamlGap.unreadable", file=name))
            return _UNREADABLE, real, chain
        chain = chain + (real,)
        if isinstance(doc, TaggedValue) and doc.tag == "!include":
            target = _resolve_include_path(real, doc.value, self.config_dir)
            if target is None:
                self.unreadable.append(review_text("yamlGap.outside"))
                return _UNREADABLE, real, chain
            return self.load(target, chain)
        return doc, real, chain

    def pieces(self, value: Any, file: str, chain: tuple[str, ...]) -> list[tuple[Any, str, tuple[str, ...]]]:
        """Expand an include tag into (content, source file, chain), one per file; a plain value is itself."""
        if not (isinstance(value, TaggedValue) and value.tag in INCLUDE_TAGS):
            return [(value, file, chain)]
        target = _resolve_include_path(file, value.value, self.config_dir)
        if target is None:
            self.unreadable.append(review_text("yamlGap.outside"))
            return []
        if value.tag == "!include":
            doc, source, after = self.load(target, chain)
            return [] if doc is _UNREADABLE else [(doc, source, after)]
        if not os.path.isdir(target):
            self.unreadable.append(review_text("yamlGap.notFolder", file=self._name(target)))
            return []
        found: list[tuple[Any, str, tuple[str, ...]]] = []
        for leaf in _iter_dir_files(target):
            doc, source, after = self.load(leaf, chain)
            if doc is _UNREADABLE or doc is None:
                continue
            # HA's merge loaders skip a file of the wrong shape.
            if (value.tag == "!include_dir_merge_list" and not isinstance(doc, list)
                    or value.tag == "!include_dir_merge_named" and not isinstance(doc, dict)):
                continue
            if value.tag == "!include_dir_list":
                doc = [doc]
            elif value.tag == "!include_dir_named":
                doc = {os.path.splitext(os.path.basename(leaf))[0]: doc}
            found.append((doc, source, after))
        return found

    def item(self, value: Any, file: str, chain: tuple[str, ...]) -> tuple[Any, str]:
        """An entry that is itself a plain !include, loaded; anything else as it is."""
        if isinstance(value, TaggedValue) and value.tag == "!include":
            loaded = self.pieces(value, file, chain)
            return (loaded[0][0], loaded[0][1]) if loaded else (_UNREADABLE, file)
        return value, file


def read_package_entries(config_dir: str, domain: str) -> tuple[list[PackageEntry], tuple[str, ...]]:
    """Every entry homeassistant.packages defines for a domain, with what could not be read.

    Follows the core config, the packages key and each package in every include form, and
    each package's labeled and unlabeled domain keys. Read only: nothing here is editable.
    """
    shape = _DOMAIN_SHAPES[domain]
    walker = _PackageWalker(config_dir)
    root, root_file, chain = walker.load(os.path.join(config_dir, CONFIGURATION_YAML), ())
    if not isinstance(root, dict):
        return [], tuple(walker.unreadable)
    found: list[PackageEntry] = []
    for core, core_file, core_chain in walker.pieces(root.get("homeassistant"), root_file, chain):
        if not isinstance(core, dict) or "packages" not in core:
            continue
        for packages, packages_file, packages_chain in walker.pieces(core["packages"], core_file, core_chain):
            if not isinstance(packages, dict):
                if packages is not None:
                    walker.unreadable.append(review_text("yamlGap.notPackages", file=walker._name(packages_file)))
                continue
            for name, package in packages.items():
                for body, body_file, body_chain in walker.pieces(package, packages_file, packages_chain):
                    if body is None:
                        continue
                    if not isinstance(body, dict):
                        walker.unreadable.append(review_text("yamlGap.notPackage", name=name))
                        continue
                    for key, value in body.items():
                        if not _is_domain_key(key, domain):
                            continue
                        for content, source, after in walker.pieces(value, body_file, body_chain):
                            if shape == "list":
                                items = content if isinstance(content, list) else [content] if content else []
                                for item in items:
                                    config, where = walker.item(item, source, after)
                                    if config is not _UNREADABLE:
                                        found.append(PackageEntry(str(name), walker._name(where), config))
                            elif isinstance(content, dict):
                                for entry_id, entry in content.items():
                                    config, where = walker.item(entry, source, after)
                                    if config is not _UNREADABLE:
                                        found.append(PackageEntry(str(name), walker._name(where), {entry_id: config}))
    return found, tuple(walker.unreadable)


def _package_matches(entries: list[PackageEntry], domain: str, entry_id: str) -> list[PackageEntry]:
    if _DOMAIN_SHAPES[domain] == "named":
        return [e for e in entries if isinstance(e.config, dict) and entry_id in e.config]
    return [e for e in entries if _entry_matches(domain, e.config, entry_id)]


def _package_holding(layout: DomainLayout, entry_id: str) -> tuple[PackageEntry | None, bool]:
    """(a package entry already using entry_id, whether every package could be read)."""
    if not layout.has_packages:
        return None, True
    entries, unreadable = read_package_entries(layout.config_dir, layout.domain)
    matches = _package_matches(entries, layout.domain, entry_id)
    return (matches[0] if matches else None), not unreadable


def _package_duplicate(entry: PackageEntry, domain: str, entry_id: str) -> OpResult:
    hint = " or omit automation_id to have an unused one generated" if domain == "automation" else ""
    return OpResult(ok=False, error_kind="already_exists", message=MSG_PACKAGE_DUPLICATE.format(
        domain=domain.capitalize(), entry_id=entry_id, package=entry.package, file=entry.file, hint=hint,
    ))


def _create_id_refusal(layout: DomainLayout, entry_id: str, exc: LocateError, *, generated_id: bool) -> OpResult | None:
    """Whether an id absent from the editor graph is free to create; the refusal when it is not.

    Packages are read: one holding the id refuses. An automation id given by the caller is
    provable only when no inline config exists and every package was read.
    """
    domain = layout.domain
    if exc.reason not in ("not_found", "ambiguous"):
        return _locate_error_result(exc)
    held, complete = _package_holding(layout, entry_id)
    if held is not None:
        return _package_duplicate(held, domain, entry_id)
    if (domain == "automation" and exc.reason == "ambiguous" and not generated_id
            and (layout.has_inline or not complete)):
        return OpResult(ok=False, error_kind="ambiguous",
                        message=MSG_CREATE_UNPROVABLE.format(domain="automation", entry_id=entry_id))
    return None


def read_package_entry(config_dir: str, domain: str, entry_id: str) -> PackageEntry | None:
    """The one package entry with entry_id, tag-encoded; None when absent or defined twice."""
    entries, _ = read_package_entries(config_dir, domain)
    named = _DOMAIN_SHAPES[domain] == "named"
    matches = [PackageEntry(e.package, e.file, encode_tags(e.config[entry_id] if named else e.config))
               for e in _package_matches(entries, domain, entry_id)]
    return matches[0] if len(matches) == 1 else None


# ---------------------------------------------------------------------------
# Locate
# ---------------------------------------------------------------------------


class LocateError(Exception):
    """Raised when an entry cannot be uniquely located in the include graph."""

    def __init__(self, reason: str, message: str) -> None:
        # reason: not_found | duplicate | ambiguous | unresolvable | parse_error
        self.reason = reason
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class LocatedEntry:
    """A uniquely located entry.

    ref_file, ref_kind and span say where it is referenced, the lines an edit splices.
    content_file names a body behind a plain !include; like a whole-file entry, writes refuse
    it.
    """

    ref_file: str
    ref_kind: str            # "list_item" | "named_value" | "whole_file"
    ref_text: str            # snapshot of ref_file's text ("" for whole_file)
    start_line: int          # 0-based inclusive; -1 for whole_file
    end_line: int            # 0-based exclusive; -1 for whole_file
    key: str | None          # script id for named kinds
    config: Any              # parsed entry (TaggedValue where tags appear)
    content_file: str | None = None


def _entry_matches(domain: str, item: Any, entry_id: str) -> bool:
    if not isinstance(item, dict):
        return False
    if domain == "scene":
        # Scene ids compare str-coerced (a YAML id may parse as an int).
        return str(item.get("id")) == entry_id
    return item.get("id") == entry_id


def _is_blank_or_comment(line: str) -> bool:
    stripped = line.strip()
    return not stripped or stripped.startswith("#")


def read_raw_text(path: str) -> str:
    """Read a file as UTF-8 text with its line endings untranslated.

    PyYAML treats CRLF as one line break, so marks and splitlines() still agree on line
    numbers, and a splice can leave every untouched byte as it was.
    """
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.read()


def line_ending(text: str) -> str:
    """The file's majority line ending: CRLF when more lines end in it than in a bare LF."""
    crlf = text.count("\r\n")
    return "\r\n" if crlf > text.count("\n") - crlf else "\n"


def with_line_ending(text: str, eol: str) -> str:
    """Convert LF-only text (a YAML dump) to the given line ending."""
    return text if eol == "\n" else text.replace("\n", eol)


def in_existing_line_ending(path: str, text: str) -> str:
    """Convert a whole-file rewrite (LF-only) to the line ending the file already uses.

    A missing file gets LF. The caller writes the result, so the writer guard still sees
    every write site.
    """
    if not os.path.isfile(path):
        return text
    return with_line_ending(text, line_ending(read_raw_text(path)))


def _parse_document(path: str) -> tuple[str, yaml.nodes.Node | None, PhoenixSafeLoader]:
    """Compose a file's single document node, keeping marks and the loader."""
    text = read_raw_text(path)
    loader = PhoenixSafeLoader(text)
    node = loader.get_single_node()
    return text, node, loader


def _item_start_line(item_node: yaml.nodes.Node, lines: list[str]) -> int:
    """Start line of a top-level list item, extended to a lone '-' line above."""
    start = item_node.start_mark.line
    if start > 0 and lines[start - 1].rstrip() == "-":
        start -= 1
    return start


class _FileScan:
    """Top-level entries of one physical YAML file, with line spans."""

    def __init__(self, path: str) -> None:
        self.path = path
        try:
            self.text, self.node, self._loader = _parse_document(path)
        except yaml.YAMLError as exc:
            raise LocateError(
                "parse_error",
                f"{os.path.basename(path)} could not be parsed: {yaml_error_detail(exc)}",
            ) from exc
        self.lines = self.text.splitlines(keepends=True)

    def document_value(self) -> Any:
        if self.node is None:
            return None
        return self._loader.construct_object(self.node, deep=True)

    def sequence_entries(self) -> list[tuple[Any, int, int]]:
        """(value, start_line, end_line) for each top-level list item."""
        if not isinstance(self.node, yaml.nodes.SequenceNode):
            return []
        starts = [_item_start_line(child, self.lines) for child in self.node.value]
        spans = self._spans(starts)
        return [
            (self._loader.construct_object(child, deep=True), spans[i][0], spans[i][1])
            for i, child in enumerate(self.node.value)
        ]

    def mapping_entries(self) -> list[tuple[str, Any, int, int]]:
        """(key, value, start_line, end_line) for each top-level mapping pair."""
        if not isinstance(self.node, yaml.nodes.MappingNode):
            return []
        starts = [key_node.start_mark.line for key_node, _ in self.node.value]
        spans = self._spans(starts)
        return [
            (
                str(key_node.value),
                self._loader.construct_object(value_node, deep=True),
                spans[i][0],
                spans[i][1],
            )
            for i, (key_node, value_node) in enumerate(self.node.value)
        ]

    def _spans(self, starts: list[int]) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        total = len(self.lines)
        for i, start in enumerate(starts):
            end = starts[i + 1] if i + 1 < len(starts) else total
            while end > start + 1 and _is_blank_or_comment(self.lines[end - 1]):
                end -= 1
            spans.append((start, end))
        return spans


def _resolve_nested_include(
    ref: TaggedValue, containing_file: str, layout: DomainLayout
) -> str:
    """Resolve a plain !include TaggedValue found inside a leaf file."""
    resolved = _resolve_include_path(containing_file, ref.value, layout.config_dir)
    if resolved is None:
        raise LocateError(
            "unresolvable", MSG_OUTSIDE_CONFIG.format(domain=layout.domain)
        )
    return resolved


def _scan_list_file(
    layout: DomainLayout,
    entry_id: str,
    path: str,
    matches: list[LocatedEntry],
    walk_path: tuple[str, ...],
) -> None:
    """Scan one physical file expected to hold a top-level LIST of entries."""
    _guard_walk(path, walk_path, layout)
    scan = _FileScan(path)
    if scan.node is None:
        return
    if isinstance(scan.node, yaml.nodes.ScalarNode):
        doc = scan.document_value()
        if isinstance(doc, TaggedValue) and doc.tag == "!include":
            nested = _resolve_nested_include(doc, path, layout)
            _scan_list_file(layout, entry_id, nested, matches, walk_path + (os.path.realpath(path),))
            return
        if layout.domain == "automation" and doc is not None:
            raise LocateError("parse_error", "Automation include must contain a list of configurations.")
        return
    if layout.domain == "automation" and not isinstance(scan.node, yaml.nodes.SequenceNode):
        raise LocateError("parse_error", "Automation include must contain a list of configurations.")
    for value, start, end in scan.sequence_entries():
        if isinstance(value, TaggedValue) and value.tag == "!include":
            nested = _resolve_nested_include(value, path, layout)
            nested_doc = _load_leaf_document(nested, layout, walk_path + (os.path.realpath(path),))
            if layout.domain == "automation" and not isinstance(nested_doc, dict):
                raise LocateError("parse_error", "Included automation must be a configuration object.")
            if _entry_matches(layout.domain, nested_doc, entry_id):
                matches.append(LocatedEntry(
                    ref_file=path, ref_kind="list_item", ref_text=scan.text,
                    start_line=start, end_line=end, key=None,
                    config=nested_doc, content_file=nested,
                ))
            continue
        if layout.domain == "automation" and not isinstance(value, dict):
            raise LocateError("parse_error", "Automation list entries must be configuration objects.")
        if _entry_matches(layout.domain, value, entry_id):
            matches.append(LocatedEntry(
                ref_file=path, ref_kind="list_item", ref_text=scan.text,
                start_line=start, end_line=end, key=None, config=value,
            ))


def _scan_named_file(
    layout: DomainLayout,
    entry_id: str,
    path: str,
    matches: list[LocatedEntry],
    walk_path: tuple[str, ...],
) -> None:
    """Scan one physical file expected to hold a top-level MAPPING of entries."""
    _guard_walk(path, walk_path, layout)
    scan = _FileScan(path)
    if scan.node is None:
        return
    if isinstance(scan.node, yaml.nodes.ScalarNode):
        doc = scan.document_value()
        if isinstance(doc, TaggedValue) and doc.tag == "!include":
            nested = _resolve_nested_include(doc, path, layout)
            _scan_named_file(layout, entry_id, nested, matches, walk_path + (os.path.realpath(path),))
        return
    for key, value, start, end in scan.mapping_entries():
        if key != entry_id:
            continue
        if isinstance(value, TaggedValue) and value.tag == "!include":
            nested = _resolve_nested_include(value, path, layout)
            nested_doc = _load_leaf_document(nested, layout, walk_path + (os.path.realpath(path),))
            matches.append(LocatedEntry(
                ref_file=path, ref_kind="named_value", ref_text=scan.text,
                start_line=start, end_line=end, key=key,
                config=nested_doc, content_file=nested,
            ))
            continue
        matches.append(LocatedEntry(
            ref_file=path, ref_kind="named_value", ref_text=scan.text,
            start_line=start, end_line=end, key=key, config=value,
        ))


def _load_leaf_document(
    path: str, layout: DomainLayout, walk_path: tuple[str, ...]
) -> Any:
    """Load a plain-included file's document, following whole-file include chains."""
    _guard_walk(path, walk_path, layout)
    scan = _FileScan(path)
    doc = scan.document_value()
    if isinstance(doc, TaggedValue) and doc.tag == "!include":
        nested = _resolve_nested_include(doc, path, layout)
        return _load_leaf_document(nested, layout, walk_path + (os.path.realpath(path),))
    return doc


def _guard_walk(path: str, walk_path: tuple[str, ...], layout: DomainLayout) -> None:
    domain = layout.domain
    real = os.path.realpath(path)
    if real in walk_path:
        raise LocateError(
            "unresolvable",
            f"configuration.yaml routes {domain} through an include cycle.",
        )
    if len(walk_path) >= MAX_INCLUDE_DEPTH:
        raise LocateError(
            "unresolvable",
            f"configuration.yaml routes {domain} through more than "
            f"{MAX_INCLUDE_DEPTH} levels of includes.",
        )
    # Containment must hold for the RESOLVED file, not just the path string:
    # a symlinked leaf inside an !include_dir_* tree can point outside the
    # config directory even though every enumerated path is inside it.
    base = os.path.realpath(layout.config_dir)
    if real != base and not real.startswith(base + os.sep):
        raise LocateError(
            "unresolvable", MSG_OUTSIDE_CONFIG.format(domain=domain)
        )
    if is_secrets_file(real):
        raise LocateError("unresolvable", MSG_SECRETS.format(domain=domain))
    if not os.path.isfile(path):
        raise LocateError(
            "parse_error",
            f"Included file {os.path.basename(path)} does not exist.",
        )


def locate_entry(layout: DomainLayout, entry_id: str) -> LocatedEntry:
    """Locate the single entry with entry_id across the domain's include graph."""
    domain = layout.domain
    shape = _DOMAIN_SHAPES[domain]
    matches: list[LocatedEntry] = []

    for target in layout.targets:
        if target.flavor == "!include":
            if not os.path.isfile(target.path):
                continue
            if shape == "list":
                _scan_list_file(layout, entry_id, target.path, matches, ())
            else:
                _scan_named_file(layout, entry_id, target.path, matches, ())
        elif target.flavor in ("!include_dir_list", "!include_dir_named"):
            for fname in _iter_dir_files(target.path):
                doc = _load_leaf_document(fname, layout, ())
                if target.flavor == "!include_dir_list":
                    if domain == "automation" and not isinstance(doc, dict):
                        raise LocateError("parse_error", "Included automation must be a configuration object.")
                    if _entry_matches(domain, doc, entry_id):
                        matches.append(LocatedEntry(
                            ref_file=fname, ref_kind="whole_file", ref_text="",
                            start_line=-1, end_line=-1, key=None, config=doc,
                        ))
                else:
                    stem = os.path.splitext(os.path.basename(fname))[0]
                    if stem == entry_id:
                        matches.append(LocatedEntry(
                            ref_file=fname, ref_kind="whole_file", ref_text="",
                            start_line=-1, end_line=-1, key=stem,
                            config={} if doc is None else doc,
                        ))
        elif target.flavor == "!include_dir_merge_list":
            for fname in _iter_dir_files(target.path):
                _scan_list_file(layout, entry_id, fname, matches, ())
        elif target.flavor == "!include_dir_merge_named":
            for fname in _iter_dir_files(target.path):
                _scan_named_file(layout, entry_id, fname, matches, ())

    if len(matches) > 1:
        files = ", ".join(sorted({os.path.basename(m.ref_file) for m in matches}))
        raise LocateError(
            "duplicate",
            MSG_DUPLICATE.format(domain=domain, entry_id=entry_id, files=files),
        )
    if not matches:
        if layout.has_packages or layout.has_inline:
            raise LocateError(
                "ambiguous", MSG_AMBIGUOUS.format(domain=domain, entry_id=entry_id)
            )
        raise LocateError(
            "not_found", MSG_NOT_FOUND[domain].format(entry_id=entry_id)
        )
    return matches[0]


# ---------------------------------------------------------------------------
# Splice + self-check
# ---------------------------------------------------------------------------


def _splice(text: str, start: int, end: int, replacement: str | None) -> str:
    """Replace lines [start, end) with replacement text (None removes them).

    text keeps its own line endings; the LF-only replacement takes the file's majority
    ending, so only the replaced lines change.
    """
    lines = text.splitlines(keepends=True)
    before = lines[:start]
    after = lines[end:]
    # Content before the splice point may lack a trailing newline (only at EOF);
    # restore it so the replacement starts on its own line.
    if replacement is not None:
        eol = line_ending(text)
        if before and not before[-1].endswith(("\n", "\r")):
            before[-1] += eol
        return "".join(before) + with_line_ending(replacement, eol) + "".join(after)
    return "".join(before) + "".join(after)


def _entries_of_text(domain: str, text: str) -> list[tuple[Any, Any]]:
    """Canonical (key, config) list of a file's top-level entries for self-checks."""
    doc = yaml.load(text, Loader=PhoenixSafeLoader)
    shape = _DOMAIN_SHAPES[domain]
    if doc is None:
        return []
    if shape == "list":
        if not isinstance(doc, list):
            return [(None, doc)]
        return [(None, item) for item in doc]
    if not isinstance(doc, dict):
        return [(None, doc)]
    return list(doc.items())


def _verify_splice(
    domain: str,
    old_text: str,
    new_text: str,
    entry_index: int,
    expect: Any,
) -> bool:
    """Verify a spliced file: all other entries unchanged, target as expected.

    expect is the new (key, config) tuple for an edit, or None for a delete.
    Returns False on any mismatch, including a file that fails to parse.
    """
    try:
        old_entries = _entries_of_text(domain, old_text)
        new_entries = _entries_of_text(domain, new_text)
    except yaml.YAMLError:
        return False
    expected = list(old_entries)
    if expect is None:
        del expected[entry_index]
    else:
        expected[entry_index] = expect
    return new_entries == expected


def _entry_index(text: str, start_line: int) -> int | None:
    """Index of the top-level entry whose span starts at start_line."""
    try:
        loader = PhoenixSafeLoader(text)
        node = loader.get_single_node()
    except yaml.YAMLError:
        return None
    lines = text.splitlines(keepends=True)
    if isinstance(node, yaml.nodes.SequenceNode):
        starts = [_item_start_line(child, lines) for child in node.value]
    elif isinstance(node, yaml.nodes.MappingNode):
        starts = [key_node.start_mark.line for key_node, _ in node.value]
    else:
        return None
    try:
        return starts.index(start_line)
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Operation wrappers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OpResult:
    """Outcome of a perform_* call.

    fallback=True means the caller uses the default file.
    """

    ok: bool
    fallback: bool = False
    error_kind: str | None = None  # refused | not_found | duplicate | ambiguous |
                                   # already_exists | conflict | io_error
    message: str | None = None
    before: Any = None             # tag-encoded prior entry (edit/delete)
    file: str | None = None        # leaf file written or removed

    @property
    def error_text(self) -> str:
        """Return the failure message, never None, for MCP content items."""
        return self.message or "The change could not be applied."


_LOCATE_KIND_MAP = {
    "not_found": "not_found",
    "duplicate": "duplicate",
    "ambiguous": "ambiguous",
    "unresolvable": "refused",
    "parse_error": "refused",
}


def _locate_error_result(exc: LocateError) -> OpResult:
    return OpResult(ok=False, error_kind=_LOCATE_KIND_MAP[exc.reason], message=exc.message)


def _layout_or_result(config_dir: str, domain: str) -> DomainLayout | OpResult:
    """Resolve the domain's include layout, or the OpResult that ends the call."""
    layout = resolve_domain_layout(config_dir, domain)
    if layout is None:
        return OpResult(ok=False, fallback=True)
    if layout.error:
        return OpResult(ok=False, error_kind="refused", message=layout.error)
    return layout


def _editor_file(config_dir: str, domain: str) -> str:
    """Home Assistant's own editor file for a domain, as a realpath."""
    return os.path.realpath(os.path.join(config_dir, DEFAULT_FILES[domain]))


def _hand_written_refusal(located: LocatedEntry, domain: str, config_dir: str) -> OpResult | None:
    """Refuse an entry HA's own editor would not change; None when it would.

    Only an entry written inline in the editor's own file is changeable, unless the edition's
    authoring hook admits it (None) or returns its own refusal.
    """
    if (
        located.content_file is None
        and located.ref_kind in ("list_item", "named_value")
        and os.path.realpath(located.ref_file) == _editor_file(config_dir, domain)
    ):
        return None
    refusal = OpResult(ok=False, error_kind="refused", message=MSG_HAND_WRITTEN.format(
        domain=domain, name=os.path.basename(located.content_file or located.ref_file),
        editor=DEFAULT_FILES[domain],
    ))
    if EDITION.authoring is None:
        return refusal
    verdict: OpResult | None = EDITION.authoring.admit_hand_written(located, domain, config_dir, refusal)
    return verdict


def _create_route(layout: DomainLayout, domain: str) -> DomainTarget | OpResult:
    """The include target a new entry goes to, or the refusal when there is none.

    That is the editor file, or else whatever the edition's authoring hook chooses: a plain
    !include file to append to, or an include directory for a new file.
    """
    editor = _editor_file(layout.config_dir, domain)
    for target in layout.targets:
        if target.flavor == "!include" and target.path == editor:
            return target
    refusal = OpResult(ok=False, error_kind="refused", message=MSG_CREATE_NO_ROUTE.format(
        domain=domain, editor=DEFAULT_FILES[domain],
    ))
    if EDITION.authoring is None:
        return refusal
    route: DomainTarget | OpResult = EDITION.authoring.hand_written_create_target(layout, domain, refusal)
    return route


def write_target_refusal(config_dir: str, domain: str, entry_id: str, *, create: bool) -> OpResult | None:
    """Refuse a change HA's own editor could not make; None when it could.

    Side-effect free, for prechecks; the write repeats it. Missing entries are left to the
    callers.
    """
    try:
        layout = _layout_or_result(config_dir, domain)
        if isinstance(layout, OpResult):
            # The fallback writes the editor file directly.
            return None if layout.fallback else layout
        if create:
            route = _create_route(layout, domain)
            if isinstance(route, OpResult):
                return route
            if domain == "script" and layout.has_packages:
                held, _ = _package_holding(layout, entry_id)
                if held is not None:
                    return _package_duplicate(held, domain, entry_id)
            return None
        try:
            located = locate_entry(layout, entry_id)
        except LocateError:
            return None
        return _hand_written_refusal(located, domain, config_dir)
    except (*FILE_WRITE_ERRORS, UnicodeError, yaml.YAMLError):
        return OpResult(ok=False, error_kind="io_error", message=(
            f"Cannot safely read the {domain} configuration. Check the YAML files and "
            "filesystem permissions before retrying."
        ))


def _write_entry_files(located: LocatedEntry, domain: str, config: dict, config_dir: str) -> OpResult:
    """Splice an edit into a located entry of the domain's editor file, or of a file the hook admitted.

    A body in a file of its own (a whole-file entry or a plain-included body) is the hook's to rewrite.
    """
    refusal = _hand_written_refusal(located, domain, config_dir)
    if refusal is not None:
        return refusal
    if located.content_file is not None or located.ref_kind == "whole_file":
        # Only the authoring hook admits these; the core refuses them above.
        written: OpResult = EDITION.authoring.rewrite_hand_written_file(located, domain, config, config_dir)
        return written
    encoded_before = encode_tags(located.config)

    # (key, config) the post-splice self-check expects to find at that index.
    # A list item has no key; a mapping entry carries its own.
    expect: tuple[str | None, dict]
    if located.ref_kind == "list_item":
        rendered = dump_tagged([config])
        expect = (None, config)
    else:
        rendered = dump_tagged({located.key: config})
        expect = (located.key, config)
    new_text = _splice(located.ref_text, located.start_line, located.end_line, rendered)
    index = _entry_index(located.ref_text, located.start_line)
    if index is None or not _verify_splice(domain, located.ref_text, new_text, index, expect):
        return OpResult(
            ok=False, error_kind="io_error",
            message="Phoenix MCP could not verify the edited file would remain intact; nothing was written.",
        )
    _refuse_if_abandoned()
    write_utf8_file_atomic(located.ref_file, new_text)
    return OpResult(ok=True, before=encoded_before, file=located.ref_file)


def automation_identity_conflict(
    entry_id: str, config: dict, current: Any, *, create: bool,
    expected_hash: str | None = None,
) -> OpResult | None:
    """Validate identity against one authoritative, tag-encoded snapshot."""
    if "id" in config and config["id"] != entry_id:
        return OpResult(ok=False, error_kind="conflict", message="config.id must match automation_id; automation IDs cannot be changed.")
    if expected_hash is not None and (not isinstance(expected_hash, str) or not expected_hash):
        return OpResult(ok=False, error_kind="conflict", message="expected_hash must be a non-empty content_hash from get_automation.")
    if current is None:
        if create:
            return None
        return OpResult(ok=False, error_kind="not_found", message=f"No automation found with id '{entry_id}'. Use the stored automation ID from list_automations, not its entity_id.")
    # Bound and quote caller-controlled labels; never include other configuration.
    def alias(value: dict) -> str:
        label = value.get("alias")
        return json.dumps(label[:160] if isinstance(label, str) else "<no alias>", ensure_ascii=True)
    labels = f"Existing alias: {alias(current)}. Proposed alias: {alias(config)}."
    if create:
        return OpResult(ok=False, error_kind="already_exists", message=(
            f"Automation id '{entry_id}' already exists. {labels} "
            "To create a separate automation, omit automation_id or choose an unused ID. "
            "To replace it intentionally, call get_automation and then edit_automation with its content_hash as expected_hash."
        ))
    if expected_hash is not None and content_hash(current) != expected_hash:
        return OpResult(ok=False, error_kind="conflict", message=(
            "This configuration changed since you last read it (expected_hash no longer matches). "
            "Re-read it and reapply your change."
        ))
    if (current.get("alias") != config.get("alias") or ("alias" in current) != ("alias" in config)) and expected_hash is None:
        return OpResult(ok=False, error_kind="conflict", message=(
            f"Changing an automation alias requires a current expected_hash. {labels} "
            "Call get_automation, review the configuration, then pass its content_hash to edit_automation. "
            "Use create_automation without automation_id for a separate automation."
        ))
    return None


def automation_write(
    config_dir: str, entry_id: str, config: dict, create: bool,
    expected_hash: str | None = None, dry_run: bool = False,
    generated_id: bool = False, reviewed_hash: str | None = None, abandoned: threading.Event | None = None,
) -> OpResult:
    """Check and write an automation in one worker job under the domain lock.

    A dry run is advisory; the committing call locates and checks again. reviewed_hash is
    what an approval's review showed, compared with the entry located here. Once `abandoned`
    is set the job raises WriteAbandonedError instead of replacing the file.
    """
    try:
        with _abandonable(abandoned):
            return _automation_write_checked(
                config_dir, entry_id, config, create, expected_hash, dry_run, generated_id, reviewed_hash)
    except (*FILE_WRITE_ERRORS, UnicodeError, yaml.YAMLError):
        return OpResult(ok=False, error_kind="io_error", message="Cannot safely read or write the automation configuration. Check the YAML files and filesystem permissions before retrying.")


def _automation_write_checked(
    config_dir: str, entry_id: str, config: dict, create: bool,
    expected_hash: str | None, dry_run: bool, generated_id: bool, reviewed_hash: str | None = None,
) -> OpResult:
    """Perform the checked operation without exposing parser payloads in errors."""
    layout = _layout_or_result(config_dir, "automation")
    if isinstance(layout, OpResult):
        if not layout.fallback:
            return layout
        path = os.path.join(config_dir, DEFAULT_FILES["automation"])
        if _resolve_include_path(os.path.join(config_dir, CONFIGURATION_YAML), path, config_dir) is None:
            return OpResult(ok=False, error_kind="refused", message="Automation file is outside the configuration directory.")
        items = load_tagged(path) if os.path.isfile(path) else []
        if items is None:
            items = []
        if contains_include_tags(items):
            return OpResult(ok=False, error_kind="refused", message="automations.yaml uses !include directives. Phoenix MCP cannot safely edit it without destroying the include structure.")
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            return OpResult(ok=False, error_kind="refused", message="automations.yaml must be a list without !include directives for fallback editing.")
        matches = [i for i, item in enumerate(items) if _entry_matches("automation", item, entry_id)]
        if len(matches) > 1:
            return OpResult(ok=False, error_kind="duplicate", message="Duplicate automation IDs exist; resolve them in Home Assistant before writing.")
        current = encode_tags(items[matches[0]]) if matches else None
        conflict = (_hash_conflict(current, ((reviewed_hash, MSG_CHANGED_SINCE_REVIEW),))
                    or automation_identity_conflict(entry_id, config, current, create=create, expected_hash=expected_hash))
        if conflict is not None:
            return conflict
        if not dry_run:
            if create:
                items.append(config)
            else:
                items[matches[0]] = config
            _refuse_if_abandoned()
            write_utf8_file_atomic(path, in_existing_line_ending(path, dump_tagged(items)))
        return OpResult(ok=True, before=current, file=path)
    try:
        located = locate_entry(layout, entry_id)
    except LocateError as exc:
        if not create:
            return _locate_error_result(exc)
        if (refusal := _create_id_refusal(layout, entry_id, exc, generated_id=generated_id)) is not None:
            return refusal
        conflict = (_hash_conflict(None, ((reviewed_hash, MSG_CHANGED_SINCE_REVIEW),))
                    or automation_identity_conflict(entry_id, config, None, create=True, expected_hash=expected_hash))
        if conflict is not None:
            return conflict
        route = _create_route(layout, "automation")
        if isinstance(route, OpResult):
            return route
        if dry_run:
            return OpResult(ok=True)
        return perform_create(config_dir, "automation", entry_id, config, generated_id=generated_id)
    if not create:
        # Before the identity checks, so an edit of hand-written YAML is refused
        # outright instead of first being asked for a content hash.
        refusal = _hand_written_refusal(located, "automation", config_dir)
        if refusal is not None:
            return refusal
    current = encode_tags(located.config)
    conflict = (_hash_conflict(current, ((reviewed_hash, MSG_CHANGED_SINCE_REVIEW),))
                or automation_identity_conflict(entry_id, config, current, create=create, expected_hash=expected_hash))
    if conflict is not None:
        return conflict
    if contains_include_tags(located.config):
        return OpResult(ok=False, error_kind="refused", message=MSG_INCLUDE_REFUSAL.format(name=os.path.basename(located.ref_file)))
    if dry_run:
        return OpResult(ok=True, before=current)
    return _write_entry_files(located, "automation", config, config_dir)


def _hash_conflict(current: Any, checks: tuple[HashCheck, ...]) -> OpResult | None:
    """The first check the tag-encoded current entry fails, as a conflict, or None."""
    observed = content_hash(current) if current is not None else REVIEWED_ABSENT
    for expected, message in checks:
        if expected is not None and observed != expected:
            return OpResult(ok=False, error_kind="conflict", message=message)
    return None


def perform_edit(
    config_dir: str, domain: str, entry_id: str, config: dict, *, checks: tuple[HashCheck, ...] = (),
) -> OpResult:
    """Replace an entry's config in place in the domain's editor file, or a file the hook admitted.

    Every check is compared with the entry located in this same call, so a change made since
    the caller's read is refused before anything is written.
    """
    layout = _layout_or_result(config_dir, domain)
    if isinstance(layout, OpResult):
        return layout
    try:
        located = locate_entry(layout, entry_id)
    except LocateError as exc:
        return _locate_error_result(exc)
    if contains_include_tags(located.config):
        return OpResult(
            ok=False, error_kind="refused",
            message=MSG_INCLUDE_REFUSAL.format(name=os.path.basename(located.ref_file)),
        )
    refusal = _hand_written_refusal(located, domain, config_dir)
    if refusal is not None:
        return refusal
    conflict = _hash_conflict(encode_tags(located.config), checks)
    if conflict is not None:
        return conflict
    return _write_entry_files(located, domain, config, config_dir)


def perform_delete(
    config_dir: str,
    domain: str,
    entry_id: str,
    expected_hash: str | None = None,
) -> OpResult:
    """Remove an entry from the domain's editor file if it still matches the reviewed content.

    A whole-file entry the authoring hook admitted is the hook's to remove; a plain-included body
    stays on disk once its reference is spliced out.
    """
    layout = _layout_or_result(config_dir, domain)
    if isinstance(layout, OpResult):
        return layout
    try:
        located = locate_entry(layout, entry_id)
    except LocateError as exc:
        return _locate_error_result(exc)
    refusal = _hand_written_refusal(located, domain, config_dir)
    if refusal is not None:
        return refusal
    encoded_before = encode_tags(located.config)
    if expected_hash is not None and content_hash(encoded_before) != expected_hash:
        return OpResult(ok=False, error_kind="conflict", message=MSG_EXPECTED_HASH_STALE)
    if located.ref_kind == "whole_file":
        # Only the authoring hook admits this; the core refuses it above.
        removed: OpResult = EDITION.authoring.unlink_hand_written_file(located, domain, config_dir)
        return removed

    new_text = _splice(located.ref_text, located.start_line, located.end_line, None)
    index = _entry_index(located.ref_text, located.start_line)
    if index is None or not _verify_splice(domain, located.ref_text, new_text, index, None):
        return OpResult(
            ok=False, error_kind="io_error",
            message="Phoenix MCP could not verify the edited file would remain intact; nothing was written.",
        )
    _refuse_if_abandoned()
    write_utf8_file_atomic(located.ref_file, new_text)
    return OpResult(ok=True, before=encoded_before, file=located.ref_file)


def perform_create(config_dir: str, domain: str, entry_id: str, config: dict, *, generated_id: bool = False) -> OpResult:
    """Create an entry in the domain's editor file, or where the authoring hook routes it."""
    layout = _layout_or_result(config_dir, domain)
    if isinstance(layout, OpResult):
        return layout

    if domain == "automation":
        try:
            existing = locate_entry(layout, entry_id)
        except LocateError as exc:
            if (refusal := _create_id_refusal(layout, entry_id, exc, generated_id=generated_id)) is not None:
                return refusal
        else:
            conflict = automation_identity_conflict(entry_id, config, encode_tags(existing.config), create=True)
            assert conflict is not None
            return conflict

    # Graph-wide duplicate check for named entries (scripts); automation identities
    # are checked above. An id in the include files or a package refuses; one absent
    # from both proceeds even when inline config or an unread package exists, and a
    # config the walker cannot parse (unresolvable/parse_error) still blocks.
    if _DOMAIN_SHAPES[domain] == "named":
        exists_msg = f"A script with id '{entry_id}' already exists. Use edit_script to update it."
        try:
            locate_entry(layout, entry_id)
        except LocateError as exc:
            if exc.reason == "duplicate":
                return OpResult(ok=False, error_kind="already_exists", message=exists_msg)
            if (refusal := _create_id_refusal(layout, entry_id, exc, generated_id=generated_id)) is not None:
                return refusal
        else:
            return OpResult(ok=False, error_kind="already_exists", message=exists_msg)

    route = _create_route(layout, domain)
    if isinstance(route, OpResult):
        return route
    if route.flavor != "!include":
        # Only the authoring hook routes to a directory; the editor route is a plain !include.
        created: OpResult = EDITION.authoring.create_hand_written_file(route, domain, entry_id, config, config_dir)
        return created
    return _create_append(route.path, _DOMAIN_SHAPES[domain], entry_id, config)


def _create_append(path: str, shape: str, entry_id: str, config: dict) -> OpResult:
    """Append an entry to a plain !include file (normally the editor file), creating it if missing."""
    text = ""
    doc = None
    if os.path.isfile(path):
        try:
            text = read_raw_text(path)
            doc = yaml.load(text, Loader=PhoenixSafeLoader)
        except (OSError, yaml.YAMLError) as exc:
            return OpResult(
                ok=False, error_kind="io_error",
                message=f"{os.path.basename(path)} could not be parsed: {yaml_error_detail(exc)}",
            )
        if isinstance(doc, TaggedValue):
            return OpResult(
                ok=False, error_kind="refused",
                message=MSG_INCLUDE_REFUSAL.format(name=os.path.basename(path)),
            )
        if doc is not None and not isinstance(doc, list if shape == "list" else dict):
            return OpResult(
                ok=False, error_kind="io_error",
                message=f"{os.path.basename(path)} does not contain the expected YAML structure.",
            )

    rendered = dump_tagged([config]) if shape == "list" else dump_tagged({entry_id: config})
    if isinstance(doc, (list, dict)) and len(doc) > 0:
        # Existing block entries: append after the last line, preserving every
        # prior byte (comments, formatting, other entries).
        line_count = len(text.splitlines(keepends=True))
        new_text = _splice(text, line_count, line_count, rendered)
    else:
        # No block entries to preserve: an empty, whitespace- or comments-only file,
        # or a bare inline "[]" / "{}" (HA's default for an empty automations,
        # scenes or scripts file). Appending after an inline "[]" would be invalid
        # YAML ("[]" is a complete flow document, so a following "- ..." is a second
        # document). Keep comment/blank lines, drop the lone empty-collection token,
        # and write the entry as a clean block document.
        kept = [ln for ln in text.splitlines(keepends=True) if ln.strip() not in ("[]", "{}")]
        prefix = "".join(kept)
        eol = line_ending(text)
        if prefix and not prefix.endswith(("\n", "\r")):
            prefix += eol
        new_text = prefix + with_line_ending(rendered, eol)

    # Verify before writing: the result must parse and its new entry must read back
    # exactly as sent, so a malformed append or a rewritten value is refused and the
    # file is never left in a state HA cannot load.
    try:
        reparsed = yaml.load(new_text, Loader=PhoenixSafeLoader)
    except yaml.YAMLError:
        reparsed = None
    if shape == "list":
        valid = isinstance(reparsed, list) and bool(reparsed) and reparsed[-1] == config
    else:
        valid = isinstance(reparsed, dict) and entry_id in reparsed and reparsed[entry_id] == config
    if not valid:
        return OpResult(
            ok=False, error_kind="io_error",
            message="Phoenix MCP could not produce a valid config file for the new entry; nothing was written.",
        )
    _refuse_if_abandoned()
    write_utf8_file_atomic(path, new_text)
    return OpResult(ok=True, file=path)


_MSG_EXISTS = {
    "script": "A script with id '{entry_id}' already exists. Use edit_script to update it.",
    "scene": "A scene with id '{entry_id}' already exists.",
    "automation": "An automation with id '{entry_id}' already exists.",
}


def write_entry(
    config_dir: str, domain: str, entry_id: str, *, mode: str, config: dict | None = None,
    checks: tuple[HashCheck, ...] = (), abandoned: threading.Event | None = None,
) -> OpResult:
    """Create, edit or delete one entry in a single worker job, routed or through the fallback.

    mode is "create", "edit" or "delete". Checks are compared with the entry as this call finds
    it. A delete's first check, when given, is its reviewed hash. Once `abandoned` is set the job
    raises WriteAbandonedError instead of replacing the file.
    """
    try:
        with _abandonable(abandoned):
            if mode == "create":
                op = perform_create(config_dir, domain, entry_id, config or {})
            elif mode == "edit":
                op = perform_edit(config_dir, domain, entry_id, config or {}, checks=checks)
            else:
                op = _checked_delete(config_dir, domain, entry_id, checks)
            if not op.fallback:
                return op
            return _fallback_write(config_dir, domain, entry_id, mode, config, checks)
    except (*FILE_WRITE_ERRORS, UnicodeError, yaml.YAMLError):
        return OpResult(ok=False, error_kind="io_error", message=(
            f"Cannot safely read or write the {domain} configuration. Check the YAML files and "
            "filesystem permissions before retrying."
        ))


def _checked_delete(config_dir: str, domain: str, entry_id: str, checks: tuple[HashCheck, ...]) -> OpResult:
    """perform_delete after every check but the first, which perform_delete compares itself."""
    layout = _layout_or_result(config_dir, domain)
    if isinstance(layout, OpResult):
        return layout
    if len(checks) > 1:
        try:
            located = locate_entry(layout, entry_id)
        except LocateError as exc:
            return _locate_error_result(exc)
        conflict = _hash_conflict(encode_tags(located.config), checks[1:])
        if conflict is not None:
            return conflict
    return perform_delete(config_dir, domain, entry_id, checks[0][0] if checks else None)


def _fallback_write(
    config_dir: str, domain: str, entry_id: str, mode: str, config: dict | None,
    checks: tuple[HashCheck, ...],
) -> OpResult:
    """Rewrite the editor file when configuration.yaml cannot be read, keeping tags opaque.

    Refuses a file using !include, duplicate ids and a file outside the configuration
    directory. !secret and !env_var values are written back as the tags they were.
    """
    path = os.path.join(config_dir, DEFAULT_FILES[domain])
    name = DEFAULT_FILES[domain]
    if _resolve_include_path(os.path.join(config_dir, CONFIGURATION_YAML), path, config_dir) is None:
        return OpResult(ok=False, error_kind="refused", message=f"{name} is outside the configuration directory.")
    if is_secrets_file(path):
        raise SecretsFileError("secrets.yaml is never read.")
    shape = _DOMAIN_SHAPES[domain]
    items: Any = load_tagged(path) if os.path.isfile(path) else None
    if items is None:
        items = [] if shape == "list" else {}
    if contains_include_tags(items):
        return OpResult(ok=False, error_kind="refused", message=MSG_INCLUDE_REFUSAL.format(name=name))
    if shape == "list":
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            return OpResult(ok=False, error_kind="refused", message=f"{name} must be a list of entries for fallback editing.")
        matches = [index for index, item in enumerate(items) if _entry_matches(domain, item, entry_id)]
        if len(matches) > 1:
            return OpResult(ok=False, error_kind="duplicate", message=MSG_DUPLICATE.format(
                domain=domain, entry_id=entry_id, files=name))
        current = encode_tags(items[matches[0]]) if matches else None
    else:
        if not isinstance(items, dict):
            return OpResult(ok=False, error_kind="refused", message=f"{name} must be a mapping of entries for fallback editing.")
        current = encode_tags(items[entry_id]) if entry_id in items else None
    if mode == "create":
        if current is not None:
            return OpResult(ok=False, error_kind="already_exists", message=_MSG_EXISTS[domain].format(entry_id=entry_id))
    elif current is None:
        return OpResult(ok=False, error_kind="not_found", message=MSG_NOT_FOUND[domain].format(entry_id=entry_id))
    else:
        conflict = _hash_conflict(current, checks)
        if conflict is not None:
            return conflict
    if shape == "list":
        if mode == "create":
            items.append(config)
        elif mode == "edit":
            items[matches[0]] = config
        else:
            items.pop(matches[0])
    elif mode == "delete":
        del items[entry_id]
    else:
        items[entry_id] = config
    _refuse_if_abandoned()
    write_utf8_file_atomic(path, in_existing_line_ending(path, dump_tagged(items)))
    return OpResult(ok=True, before=current, file=path)


def read_entry(config_dir: str, domain: str, entry_id: str) -> Any:
    """Read an entry's current config, tag-encoded, best-effort; None if absent.

    Falls back to the default file only when configuration.yaml is missing or unparseable. A
    layout error is authoritative, keeping diffs in step with what is editable.
    """
    layout = resolve_domain_layout(config_dir, domain)
    if layout is not None and layout.error:
        return None
    if layout is None:
        path = os.path.join(config_dir, DEFAULT_FILES[domain])
        if not os.path.isfile(path):
            return None
        try:
            doc = load_tagged(path)
        except Exception:  # best-effort probe
            return None
        if _DOMAIN_SHAPES[domain] == "named":
            if isinstance(doc, dict) and entry_id in doc:
                return encode_tags(doc[entry_id])
            return None
        if isinstance(doc, list):
            for item in doc:
                if _entry_matches(domain, item, entry_id):
                    return encode_tags(item)
        return None
    try:
        located = locate_entry(layout, entry_id)
    except LocateError:
        return None
    return encode_tags(located.config)
