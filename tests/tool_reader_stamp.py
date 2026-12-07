"""Record which agent text each Tool Reference reader copy was written from, and report the drift.

The Guide's Tool Reference shows a reader copy (guideTools.description and
guideTools.parameter in the English catalog) in place of the text the agent
receives, which stays as it is in tool_defs.py. When that agent text changes,
the reader copy may now describe the old behavior. This stamps a fingerprint of
the agent text behind each English reader copy into
tests/contract/tool_reader_hashes.json; tests/test_tool_reader_drift.py fails
when the agent text moves and the copy has not been reviewed and stamped again.
Translations of the reader copy follow the English through the catalogs' own
source stamps (scripts/i18n_source_stamp.py).

A tool or parameter without a reader copy shows the agent's text, which is
allowed; --missing lists the long descriptions that still have none.

Run: venv/bin/python -m tests.tool_reader_stamp              (stamp every reader copy)
     venv/bin/python -m tests.tool_reader_stamp <key> ...    (stamp only these keys)
     venv/bin/python -m tests.tool_reader_stamp --check
     venv/bin/python -m tests.tool_reader_stamp --missing
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BASELINE = REPO / "tests" / "contract" / "tool_reader_hashes.json"
REFERENCE = REPO / "frontend_src" / "guide" / "tool_reference.json"
CATALOG = REPO / "custom_components" / "phoenix_mcp" / "catalogs" / "en.json"
#: A description longer than this, in words, should have a reader copy; --missing lists those without.
LONG_DESCRIPTION_WORDS = 100

COMMENT = (
    "Fingerprints of the agent text each English Tool Reference reader copy was written from. "
    "Written by tests/tool_reader_stamp.py, read by tests/test_tool_reader_drift.py. "
    "A mismatch means the agent text changed and the reader copy needs a review."
)


def tool_of(key: str) -> str:
    """The tool a reader copy key belongs to: description.<tool> or parameter.<tool>.<path>."""
    return key.split(".")[1]


def other_edition(copy: dict[str, str], agent: dict[str, str]) -> set[str]:
    """Reader copy of Pro tools this build does not have: checked in the Pro build, set aside here.

    Every Guide page and panel string lives in the core, Pro's included, but only the Pro build has
    its tools' agent text. The Pro build runs this same check with that text present.
    """
    from custom_components.phoenix_mcp.edition_types import PRO_TOOLS

    present = {tool_of(key) for key in agent}
    return {key for key in copy if tool_of(key) in PRO_TOOLS and tool_of(key) not in present}


def digest(value: str) -> str:
    """Short, stable fingerprint of one agent text."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def _parameters(schema: dict, path: tuple[str, ...] = ()) -> list[tuple[tuple[str, ...], str | None]]:
    """Every parameter path with its description, walked as the Guide's parameterTexts walks it."""
    out: list[tuple[tuple[str, ...], str | None]] = []
    for name, prop in (schema.get("properties") or {}).items():
        at = (*path, name)
        out.append((at, prop.get("description")))
        for alt in [*prop.get("oneOf", []), *prop.get("anyOf", [])]:
            if alt.get("properties"):
                out += _parameters(alt, at)
            if (alt.get("items") or {}).get("properties"):
                out += _parameters(alt["items"], at)
        if prop.get("properties"):
            out += _parameters(prop, at)
        if (prop.get("items") or {}).get("properties"):
            out += _parameters(prop["items"], at)
    return out


def agent_texts(reference: dict | None = None) -> dict[str, str]:
    """The agent text behind every key a reader copy can have, from the registry's copy for the Guide."""
    data = reference if reference is not None else json.loads(REFERENCE.read_text(encoding="utf-8"))
    texts: dict[str, str] = {}
    for tool in data["tools"]:
        texts[f"description.{tool['name']}"] = tool["description"]
        for path, description in _parameters(tool["inputSchema"]):
            if description:
                texts[f"parameter.{tool['name']}.{'.'.join(path)}"] = description
    return texts


def reader_copy(catalog: dict | None = None) -> dict[str, str]:
    """The English reader copy, by key, as the Guide's build reads it (readerCopy in build.ts)."""
    tools = (catalog if catalog is not None else json.loads(CATALOG.read_text(encoding="utf-8"))).get("guideTools", {})
    out = {f"description.{tool}": text for tool, text in tools.get("description", {}).items()}
    for tool, by_path in tools.get("parameter", {}).items():
        out.update({f"parameter.{tool}.{path}": text for path, text in by_path.items()})
    return out


def load_baseline() -> dict[str, str]:
    if not BASELINE.exists():
        return {}
    return json.loads(BASELINE.read_text(encoding="utf-8")).get("stamps", {})


def audit(agent: dict[str, str], copy: dict[str, str], stamped: dict[str, str]) -> dict[str, list[str]]:
    """Classify the reader copy against its stamps. Pure, so it can be tested directly.

    stale: the agent text changed since this copy was written or last reviewed.
    unstamped: a reader copy nothing fingerprints, so nothing would notice drift.
    unknown: a reader copy for a key with no agent text (a removed tool or parameter, or a typo).
    orphaned: a stamp whose reader copy is gone.
    """
    return {
        "stale": sorted(k for k in copy if k in agent and k in stamped and stamped[k] != digest(agent[k])),
        "unstamped": sorted(k for k in copy if k in agent and k not in stamped),
        "unknown": sorted(k for k in copy if k not in agent and k not in other_edition(copy, agent)),
        "orphaned": sorted(k for k in stamped if k not in copy),
    }


def report(problems: dict[str, list[str]], agent: dict[str, str]) -> str:
    """The drift as text, naming each tool and parameter and what to run."""
    lines: list[str] = []
    if problems["stale"]:
        lines.append("The agent text changed since these reader copies were written; review each, then stamp it:")
        lines += [f"  {key}\n    agent text now: {agent[key]!r}" for key in problems["stale"]]
    if problems["unstamped"]:
        lines.append("Reader copy never stamped, so nothing would report drift on it:")
        lines += [f"  {key}" for key in problems["unstamped"]]
    if problems["unknown"]:
        lines.append("Reader copy for no tool description or described parameter (removed, renamed or mistyped):")
        lines += [f"  {key}" for key in problems["unknown"]]
    if problems["orphaned"]:
        lines.append("Stamped, but the reader copy is gone:")
        lines += [f"  {key}" for key in problems["orphaned"]]
    if lines:
        lines.append("\nRun: venv/bin/python -m tests.tool_reader_stamp <key> ...")
    return "\n".join(lines)


def missing(reference: dict | None = None, copy: dict[str, str] | None = None) -> list[str]:
    """Tools whose agent description is long and that have no reader copy, longest first."""
    data = reference if reference is not None else json.loads(REFERENCE.read_text(encoding="utf-8"))
    written = copy if copy is not None else reader_copy()
    long = [(len(tool["description"].split()), tool["name"]) for tool in data["tools"]]
    return [name for words, name in sorted(long, reverse=True)
            if words > LONG_DESCRIPTION_WORDS and f"description.{name}" not in written]


def stamp(keys: set[str] | None = None) -> int:
    """Fingerprint the agent text behind each reader copy: all of them, or only `keys`."""
    agent, copy = agent_texts(), reader_copy()
    if keys is None:
        # Stamps of the other edition's tools are kept as they are; that edition's build stamps them.
        keys = set(copy) - other_edition(copy, agent)
    unknown = sorted(k for k in keys if k not in agent or k not in copy)
    if unknown:
        print("REFUSED: no reader copy, or no agent text, for:\n  " + "\n  ".join(unknown))
        return 1
    stamps = {k: v for k, v in load_baseline().items() if k in copy}
    stamps.update({k: digest(agent[k]) for k in keys})
    BASELINE.write_text(
        json.dumps({"_comment": COMMENT, "stamps": dict(sorted(stamps.items()))}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"stamped {len(keys)} reader copies")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--check" in args:
        agent = agent_texts()
        text = report(audit(agent, reader_copy(), load_baseline()), agent)
        print(text or "reader copy matches its agent text")
        return 1 if text else 0
    if "--missing" in args:
        names = missing()
        print("\n".join(names) if names else f"every description over {LONG_DESCRIPTION_WORDS} words has a reader copy")
        return 0
    keys = {a for a in args if not a.startswith("--")}
    return stamp(keys or None)


if __name__ == "__main__":
    sys.exit(main())
