"""The panel's string catalog, and the endpoint that serves it.

Phoenix serves these strings itself from catalogs/: hassfest validates
translations/en.json against a CLOSED set of Home Assistant categories, so only HA's own
sections may live in translations/. catalog_text.panel_catalog therefore reimplements two
behaviours HA's translation loader would otherwise provide, and this file pins both
because both fail SILENTLY:

  - English backing. A key a translator has not reached must resolve to the
    English string, not to a raw dotted key rendered in the panel.
  - Placeholder mismatch drops the translation. The panel interpolates by name,
    so a renamed placeholder renders a broken sentence and an invented one
    prints a token no caller passes; the English string is kept instead.

A locale-validation script already refuses to ship a mismatched locale, so the
drop rule is the runtime backstop for a hand-edited install. It is tested
anyway: a backstop that never runs in a test is one nobody knows is broken.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.phoenix_mcp import catalog_text
from custom_components.phoenix_mcp.admin.settings import PhoenixAdminCatalogView
from custom_components.phoenix_mcp.const import CATALOGS_DIR


@pytest.fixture(autouse=True)
def _reload_shipped_catalogs(monkeypatch):
    """Catalogs are loaded once into memory, so a test that swaps the directory reloads after.

    The swap is undone first: monkeypatch may tear down after this fixture (an
    earlier autouse fixture can request it), and reloading while it still points
    at a test folder leaves the next test on this worker with fake catalogs.
    """
    yield
    monkeypatch.undo()
    catalog_text.load_catalogs()


def _fake_catalogs(tmp_path, monkeypatch, **languages: dict) -> None:
    for language, doc in languages.items():
        (tmp_path / f"{language}.json").write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setattr(catalog_text, "CATALOGS_DIR", tmp_path)
    catalog_text.load_catalogs()


def test_english_is_flattened_to_dotted_keys() -> None:
    catalog = catalog_text.panel_catalog("en")
    assert catalog, "the shipped English catalog is empty"
    assert catalog["common.loading"]
    assert all("." in key for key in catalog), "keys must be dotted, not nested"


@pytest.mark.parametrize("language", ["zh-Hans", "ko"])
def test_shipped_locale_is_backed_by_english(language: str) -> None:
    """Every English key resolves in a translated locale, translated or not."""
    english = catalog_text.panel_catalog("en")
    translated_catalog = catalog_text.panel_catalog(language)
    assert set(english) <= set(translated_catalog)
    translated = [k for k in english if translated_catalog[k] != english[k]]
    # Not vacuous: each selected locale is a real translation, so most keys must differ.
    assert len(translated) > len(english) // 2


def test_missing_key_falls_back_to_english(tmp_path, monkeypatch) -> None:
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={"panel": {"a": "Alpha", "b": "Beta"}},
        de={"panel": {"a": "translated"}},
    )
    assert catalog_text.panel_catalog("de-DE") == {"a": "translated", "b": "Beta"}


@pytest.mark.parametrize(
    "translated",
    [
        "缺少占位符",              # dropped the placeholder
        "重命名了 {other}",        # renamed it
        "多了一个 {name} {extra}",  # invented a second one
    ],
)
def test_placeholder_mismatch_keeps_the_english(tmp_path, monkeypatch, translated) -> None:
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={"panel": {"greet": "Hello {name}"}},
        de={"panel": {"greet": translated}},
    )
    assert catalog_text.panel_catalog("de-DE")["greet"] == "Hello {name}"


def test_matching_placeholders_are_kept(tmp_path, monkeypatch) -> None:
    """The guard above must not be refusing everything."""
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={"panel": {"greet": "Hello {name}"}},
        de={"panel": {"greet": "你好 {name}"}},
    )
    assert catalog_text.panel_catalog("de-DE")["greet"] == "你好 {name}"


def test_unknown_language_is_english(tmp_path, monkeypatch) -> None:
    """A language with no file at all is not an error; it is English."""
    _fake_catalogs(tmp_path, monkeypatch, en={"panel": {"a": "Alpha"}})
    assert catalog_text.panel_catalog("kl") == {"a": "Alpha"}


def test_regional_language_variants_use_the_closest_catalog(tmp_path, monkeypatch) -> None:
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={"panel": {"label": "English"}},
        de={"panel": {"label": "Deutsch"}},
        **{
            "zh-Hans": {"panel": {"label": "简体中文"}},
            "zh-Hant": {"panel": {"label": "繁體中文"}},
        },
    )
    assert catalog_text.panel_catalog("zh-TW")["label"] == "繁體中文"
    assert catalog_text.panel_catalog("zh-HK")["label"] == "繁體中文"
    assert catalog_text.panel_catalog("zh-MO")["label"] == "繁體中文"
    assert catalog_text.panel_catalog("zh-CN")["label"] == "简体中文"
    assert catalog_text.panel_catalog("de-DE")["label"] == "Deutsch"


def test_backend_rendered_strings_use_the_same_locale_mapping(tmp_path, monkeypatch) -> None:
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={
            "notification": {"rate_limit.title": "English notification"},
            "voice": {"unavailable": "English voice"},
        },
        de={"notification": {"rate_limit.title": "Nederlandse melding"}},
        **{"zh-Hant": {"voice": {"unavailable": "繁體中文語音"}}},
    )

    class _Config:
        language = "de-DE"

    class _Hass:
        config = _Config()

    assert catalog_text.notification_text(_Hass(), "rate_limit.title") == "Nederlandse melding"
    assert catalog_text.voice_text("zh-HK", "unavailable") == "繁體中文語音"


class _GermanConfig:
    language = "de-DE"


class _GermanHass:
    config = _GermanConfig()


@pytest.mark.parametrize(
    "translated",
    [
        "Schlüssel {name} hat sein Limit erreicht.",   # renamed the placeholder
        "Ein Schlüssel hat sein Limit erreicht.",      # dropped it
        "Schlüssel '{access_key}' {extra}",            # invented a second one
        "Schlüssel '{access_key' am Limit.",           # stray brace: does not parse
        "Schlüssel '{access_key!z}' am Limit.",        # parses, cannot format
    ],
)
def test_backend_rendered_mismatch_keeps_the_english(tmp_path, monkeypatch, translated) -> None:
    """Notification and voice text fall back like the panel, rather than raising.

    These render after an approval is saved and inside voice error handling, so an
    exception there would leave a pending approval with no notification.
    """
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        de={
            "notification": {"rate_limit.message": translated},
            "voice": {"local_state": translated.replace("access_key", "state")},
        },
    )
    assert catalog_text.notification_text(_GermanHass(), "rate_limit.message", access_key="k1") == (
        "Phoenix MCP: access key 'k1' has hit its rate limit."
    )
    assert catalog_text.voice_text("de", "local_state", name="Lampe", state="an") == "Lampe: an."


def test_backend_rendered_matching_translation_is_used(tmp_path, monkeypatch) -> None:
    """The guard above must not be refusing everything."""
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        de={
            "notification": {"rate_limit.message": "Schlüssel '{access_key}' am Limit."},
            "voice": {"local_state": "{name} ist {state}."},
        },
    )
    assert catalog_text.notification_text(_GermanHass(), "rate_limit.message", access_key="k1") == (
        "Schlüssel 'k1' am Limit."
    )
    assert catalog_text.voice_text("de", "local_state", name="Lampe", state="an") == "Lampe ist an."


def test_a_plural_category_english_lacks_is_checked_against_its_other_form(tmp_path, monkeypatch) -> None:
    """Polish few and many have no English key; a renamed placeholder there is dropped too."""
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={"panel": {"n": {"one": "{count} profile", "other": "{count} profiles"}}},
        pl={"panel": {"n": {"one": "{count} profil", "few": "{cnt} profile", "many": "{count} profili",
                            "other": "{count} profilu"}}},
    )
    catalog = catalog_text.panel_catalog("pl")
    assert "n.few" not in catalog
    assert catalog["n.many"] == "{count} profili" and catalog["n.other"] == "{count} profilu"


def test_unparseable_panel_translation_keeps_the_english(tmp_path, monkeypatch) -> None:
    """A stray brace drops that one string instead of failing the whole catalog."""
    _fake_catalogs(
        tmp_path,
        monkeypatch,
        en={"panel": {"greet": "Hello {name}", "other": "Other"}},
        de={"panel": {"greet": "Hallo {name", "other": "Andere"}},
    )
    assert catalog_text.panel_catalog("de-DE") == {"greet": "Hello {name}", "other": "Andere"}


def test_only_the_panel_section_is_served() -> None:
    """notification and voice are backend-rendered and never reach the browser."""
    catalog = catalog_text.panel_catalog("en")
    assert not any(key.startswith(("notification.", "voice.")) for key in catalog)


def test_catalogs_dir_is_not_the_translations_dir() -> None:
    """hassfest must never see Phoenix's own catalog sections.

    Pointing CATALOGS_DIR back at translations/ would pass every other test in this file
    and fail HACS validation instead.
    """
    assert CATALOGS_DIR.name == "catalogs"
    translations = CATALOGS_DIR.parent / "translations"
    shipped = json.loads((translations / "en.json").read_text(encoding="utf-8"))
    allowed = {"config", "entity", "issues"}
    assert set(shipped) <= allowed, (
        f"translations/en.json carries {sorted(set(shipped) - allowed)},"
        " which hassfest rejects as an unknown category"
    )


def test_strings_json_and_the_english_translation_hold_the_same_text() -> None:
    """strings.json is the source hassfest reads; Home Assistant shows translations/en.json."""
    root = CATALOGS_DIR.parent
    source = json.loads((root / "strings.json").read_text(encoding="utf-8"))
    assert source == json.loads((root / "translations" / "en.json").read_text(encoding="utf-8"))


def _admin_request(is_admin: bool = True) -> MagicMock:
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER

    user = MagicMock()
    user.is_admin = is_admin
    request = MagicMock()
    request.get = MagicMock(
        side_effect=lambda k, default=None: {
            KEY_HASS_USER: user,
            KEY_AUTHENTICATED: True,
        }.get(k, default)
    )
    request.__getitem__ = MagicMock(side_effect=lambda k: "rid-1")
    return request


async def _get(language: str):
    view = PhoenixAdminCatalogView()
    view.hass = MagicMock()
    view.hass.async_add_executor_job = AsyncMock(
        side_effect=lambda fn, *args: fn(*args)
    )
    # Keyword, not positional: require_admin forwards **kwargs only, which is
    # how aiohttp hands a path parameter to the handler.
    return await view.get(_admin_request(), language=language)


async def test_endpoint_serves_the_catalog() -> None:
    # Another test may have loaded an empty catalog folder; use the shipped one.
    catalog_text.load_catalogs()
    resp = await _get("en")
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["language"] == "en"
    assert body["resources"]["common.loading"]


async def test_endpoint_is_admin_only() -> None:
    view = PhoenixAdminCatalogView()
    view.hass = MagicMock()
    resp = await view.get(_admin_request(is_admin=False), language="en")
    assert resp.status == 403


async def test_endpoint_404s_when_the_catalog_cannot_be_read(tmp_path, monkeypatch) -> None:
    """An empty catalog is a broken install, not a language the panel should render."""
    monkeypatch.setattr(catalog_text, "CATALOGS_DIR", tmp_path)
    catalog_text.load_catalogs()
    resp = await _get("en")
    assert resp.status == 404


async def test_endpoint_serves_the_catalog_while_setup_is_incomplete() -> None:
    """The panel needs its strings to say setup is incomplete; other admin views refuse."""
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminSettingsView
    from custom_components.phoenix_mcp.const import RUNTIME_READY_KEY

    # The previous test points CATALOGS_DIR at an empty folder; this one needs
    # the shipped catalogs whatever order the file runs in.
    catalog_text.load_catalogs()
    view = PhoenixAdminCatalogView()
    view.hass = MagicMock()
    view.hass.data = {RUNTIME_READY_KEY: False}
    view.hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))
    resp = await view.get(_admin_request(), language="en")
    assert resp.status == 200
    assert json.loads(resp.text)["resources"]["common.loading"]
    # Still admin-only before setup finishes.
    assert (await view.get(_admin_request(is_admin=False), language="en")).status == 403
    # Positive control: an ordinary admin view still waits for setup.
    settings = PhoenixAdminSettingsView()
    settings.hass = view.hass
    assert (await settings.get(_admin_request())).status == 503
