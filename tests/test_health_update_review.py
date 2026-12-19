"""Release-note review of pending updates: unread notes are never a score.

Home Assistant Core's update entity offers no release notes, only a link, and the OS entity offers
only its reboot notice; empty notes would read as routine to the decision model. Such an update is
marked not read without any model call or account, and is not cached, while readable notes are
scored and kept under the current cache prefix. Scores kept before notes were checked are dropped.
Long notes reach the model with their start and any breaking section listed past the cut.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.components.update import UpdateEntity
from homeassistant.core import HomeAssistant
import pytest

from custom_components.phoenix_mcp.health import update_review
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.store import HealthStore

REBOOT = "<ha-alert alert-type='info'>The system will reboot to install the update.</ha-alert>\n"


class _NoNotes(UpdateEntity):
    """Like Home Assistant Core's update entity: no release notes feature, no summary."""

    _attr_title = "Home Assistant Core"


class _Notes(UpdateEntity):
    """An update that ships release notes, like an add-on's changelog."""

    def __init__(self, notes: str) -> None:
        self._notes = notes

    async def async_release_notes(self) -> str | None:
        return self._notes


def _update(entity_id: str, latest: str = "2.0") -> Finding:
    return Finding("updates", "update_pending", "low", "entity", entity_id, entity_id,
                   params={"installed": "1.0", "latest": latest, "days": 3})


def _home(hass: HomeAssistant, entities: dict[str, UpdateEntity]) -> None:
    hass.data.setdefault("entity_components", {})["update"] = SimpleNamespace(get_entity=entities.get)
    for entity_id in entities:
        hass.states.async_set(entity_id, "on", {})


def _data(account: str | None = None, reviews: dict | None = None):
    store = HealthStore()
    store.update_reviews = dict(reviews or {})
    settings = SimpleNamespace(decision_provider_id=account, decision_request_budget=10, decision_timeout_ms=5000,
                               kill_switch=False)
    return SimpleNamespace(health_store=store, store=SimpleNamespace(get_settings=lambda: settings), decision_budget=None)


@pytest.mark.parametrize(("notes", "readable"), [
    ("", False), (REBOOT, False), ("<p>  </p>", False), ("## Fixes\n- Faster startup", True),
    (REBOOT + "Breaking: the old sensor is removed.", True),
])
def test_notes_say_something_only_beyond_home_assistant_s_own_notices(notes, readable):
    assert update_review.notes_readable(notes) is readable


async def test_core_s_missing_notes_read_as_empty_from_the_real_update_entity(hass: HomeAssistant):
    _home(hass, {"update.core": _NoNotes()})
    assert await update_review._release_notes(hass, "update.core", {}) == ""


async def test_unread_notes_are_marked_without_a_model_or_account_and_old_scores_are_dropped(hass: HomeAssistant):
    _home(hass, {"update.core": _NoNotes(), "update.os": _Notes(REBOOT), "update.addon": _Notes("## Fixes")})
    findings = [_update("update.core"), _update("update.os"), _update("update.addon")]
    data = _data(reviews={"update.core|2.0": "routine", "update.addon|2.0": "routine"})
    await update_review.review_updates(hass, data, findings)
    by = {finding.object_id: finding for finding in findings}
    assert by["update.core"].params["review"] == by["update.os"].params["review"] == "not_read"
    assert "review" not in by["update.addon"].params  # readable, but no account to score it
    assert data.health_store.update_reviews == {}
    assert all(finding.severity == "low" for finding in findings)


async def test_readable_notes_are_scored_and_kept_while_unread_ones_are_not(hass: HomeAssistant, monkeypatch):
    _home(hass, {"update.core": _NoNotes(), "update.addon": _Notes("Removed: the legacy API.")})
    asked: list[dict] = []

    class Provider:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def request_evaluation(self, _session, facts, _question, _timeout):
            asked.append(facts)
            return {}

        @staticmethod
        def _parse_choice(_body, _choices, _name):
            return {"choice": "breaking"}

    monkeypatch.setattr(update_review, "_get_secret_store", AsyncMock(return_value=SimpleNamespace(
        resolve=lambda *_a, **_k: SimpleNamespace(kind="test"))))
    monkeypatch.setattr(update_review, "PROVIDER_DEFINITIONS", {"test": SimpleNamespace(adapter=None)})
    monkeypatch.setattr(update_review, "DecisionProvider", Provider)
    monkeypatch.setattr(update_review, "confident_choice", lambda _answer: True)
    findings = [_update("update.core"), _update("update.addon")]
    # A score in an old form is dropped without taking the place of the key the review is recorded under.
    data = _data(account="acct", reviews={"update.gone|1.0": "routine"})
    keys: list = []

    async def recorded(_data, key, _cfg, _step, _payload, ask, _summary):
        keys.append(key)
        return await ask()

    monkeypatch.setattr(update_review, "recorded_review", recorded)
    key = object()
    await update_review.review_updates(hass, data, findings, key)
    assert keys == [key]
    core, addon = findings
    assert [facts["title"] for facts in asked] == ["update.addon"]
    assert core.params["review"] == "not_read" and core.severity == "low"
    assert addon.params["review"] == "breaking" and addon.severity == "high"
    assert data.health_store.update_reviews == {f"{update_review.CACHE_PREFIX}update.addon|2.0": "breaking"}
    # The kept score answers the next scan without reading the notes or asking again.
    again = [_update("update.addon")]
    await update_review.review_updates(hass, data, again)
    assert again[0].params["review"] == "breaking" and len(asked) == 1


def test_long_notes_keep_their_start_and_a_breaking_section_listed_late():
    notes = "## Fixes\n" + "- Fixed a thing.\n" * 300 + "## Breaking changes\n- The light option is removed.\n"
    excerpt = update_review.notes_excerpt(notes)
    assert len(excerpt) <= update_review.NOTES_LIMIT
    assert excerpt.startswith("## Fixes\n") and "## Breaking changes\n- The light option is removed." in excerpt
    plain = "x" * (update_review.NOTES_LIMIT + 10)
    assert update_review.notes_excerpt(plain) == plain[:update_review.NOTES_LIMIT]
    assert update_review.notes_excerpt("short") == "short"


@pytest.mark.parametrize("separator", ["\n", " ", "</p><p>"])
def test_a_breaking_change_late_in_one_long_paragraph_is_kept(separator):
    limit = update_review.NOTES_LIMIT
    notes = ("Routine work. " * limit)[:limit + 100] + separator + "Breaking change: The old switch is removed."
    excerpt = update_review.notes_excerpt(notes)
    assert len(excerpt) <= limit
    assert excerpt.startswith("Routine work.")
    assert "Breaking change: The old switch is removed." in excerpt


def test_a_breaking_word_across_the_cut_is_kept_whole():
    head = update_review.NOTES_LIMIT // 2
    notes = "a" * (head - 4) + " incompatible with the old option." + "b" * update_review.NOTES_LIMIT
    excerpt = update_review.notes_excerpt(notes)
    assert "incompatible with the old option." in excerpt and len(excerpt) <= update_review.NOTES_LIMIT


async def test_the_model_reads_the_breaking_change_from_one_long_paragraph(hass: HomeAssistant, monkeypatch):
    """What the provider receives, read from a real update entity, holds the late breaking change."""
    notes = ("Routine work. " * 200) + "Breaking change: The old switch is removed."
    _home(hass, {"update.addon": _Notes(notes)})
    asked: list[dict] = []

    class Provider:
        def __init__(self, *_args, **_kwargs) -> None:
            pass

        async def request_evaluation(self, _session, facts, _question, _timeout):
            asked.append(facts)
            return {}

        @staticmethod
        def _parse_choice(_body, _choices, _name):
            return {"choice": "breaking"}

    async def recorded(_data, _key, _cfg, _step, _payload, ask, _summary):
        return await ask()

    monkeypatch.setattr(update_review, "_get_secret_store", AsyncMock(return_value=SimpleNamespace(
        resolve=lambda *_a, **_k: SimpleNamespace(kind="test"))))
    monkeypatch.setattr(update_review, "PROVIDER_DEFINITIONS", {"test": SimpleNamespace(adapter=None)})
    monkeypatch.setattr(update_review, "DecisionProvider", Provider)
    monkeypatch.setattr(update_review, "confident_choice", lambda _answer: True)
    monkeypatch.setattr(update_review, "recorded_review", recorded)
    await update_review.review_updates(hass, _data(account="acct"), [_update("update.addon")])
    assert len(asked) == 1 and len(asked[0]["notes"]) <= update_review.NOTES_LIMIT
    assert "Breaking change: The old switch is removed." in asked[0]["notes"]
