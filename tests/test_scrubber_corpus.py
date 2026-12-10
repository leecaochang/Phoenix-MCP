"""One corpus of credentials in the shapes integrations write them, held to every scrubber an agent's text passes."""

from __future__ import annotations

import json

import pytest

from custom_components.phoenix_mcp.redaction import (
    mask_addresses_in, redact_diagnostics, redact_secrets_in_text, redact_structure, scrub_error_text, _scrub_log_text,
)

_KEY_BODY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"
_PEM = f"-----BEGIN PRIVATE KEY-----\n{_KEY_BODY}\nq8Zt\n-----END PRIVATE KEY-----"
CORPUS = {
    "pem": (f"TLS setup failed with key {_PEM} for hub", _KEY_BODY),
    "pem cut short": (f"loaded -----BEGIN RSA PRIVATE KEY-----\n{_KEY_BODY}", _KEY_BODY),
    "xml": ("<s:Header><wsse:Password Type=\"x#PasswordText\">Hunter2Cam</wsse:Password></s:Header>", "Hunter2Cam"),
    "github": ("clone with github_pat_11ABCDEFG0abcdefghijkl_mnopqrstuv", "github_pat_11"),
    "option": ("ran backup --password Hunter2Nas --host nas", "Hunter2Nas"),
    "userinfo": ("GET https://anna:Hunter2Web@nas.example/b?token=abc123def456", "Hunter2Web"),
}
SCRUBBERS = {
    "log": _scrub_log_text, "text": redact_secrets_in_text, "structure": redact_structure,
    "diagnostics": redact_diagnostics, "error": scrub_error_text,
}


@pytest.mark.parametrize("shape", CORPUS)
@pytest.mark.parametrize("scrubber", SCRUBBERS)
def test_every_scrubber_takes_every_shape(scrubber, shape):
    text, credential = CORPUS[shape]
    out = SCRUBBERS[scrubber](text)
    assert credential not in out and "<redacted>" in out


def test_harmless_markup_and_options_stay():
    for text in ("<soap:Body><Status>ok</Status></soap:Body>", "ran esphome --device nas --port 8266",
                 "-----BEGIN CERTIFICATE-----\nMIIC\n-----END CERTIFICATE-----"):
        assert _scrub_log_text(text) == text


@pytest.mark.parametrize("container", [list, tuple, set, frozenset])
def test_a_tuple_or_a_set_is_scrubbed_like_a_list(container):
    values = container(["Authorization: Bearer abcdefghijklmnop", "http://192.168.1.50:8123"])
    for scrub in (redact_structure, redact_diagnostics):
        assert "abcdefghijklmnop" not in json.dumps(scrub({"seen": values}))
    assert "192.168.1.50" not in json.dumps(mask_addresses_in({"seen": values}))
    assert "192.168.1.50" not in json.dumps(redact_diagnostics({"seen": values}))


def test_error_text_is_scrubbed_whole_and_then_cut():
    """A credential across the cut would lose the end that makes it look like one."""
    text = "x" * 470 + " https://anna:Hunter2Web@nas.example/backup"
    assert "Hunter2" not in scrub_error_text(text) and len(scrub_error_text(text)) <= 500
