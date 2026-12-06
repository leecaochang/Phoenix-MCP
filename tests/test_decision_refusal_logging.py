"""A provider that refuses every request warns once per window, and its error sentence is scrubbed before it is clipped.

The Home Assistant log gets one warning per provider kind, status and reason in a window and
debug lines after it, so an outage cannot fill the log at the request rate. A credential the
provider echoes across the clipping point is masked, not kept as a prefix.
"""

from __future__ import annotations

import json
import logging
from unittest.mock import patch

import pytest

from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROVIDER_DETAIL_CHARS
from custom_components.phoenix_mcp.provider_error_text import provider_error_detail
from custom_components.phoenix_mcp.routing import decision_provider

_WARNED = "custom_components.phoenix_mcp.routing.decision_provider._refusal_warned"


def _warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records
            if record.levelno == logging.WARNING and "answered HTTP" in record.getMessage()]


def test_a_repeated_refusal_warns_once_per_window(caplog):
    caplog.set_level(logging.DEBUG, logger=decision_provider.__name__)
    with patch.dict(_WARNED, clear=True), patch.object(decision_provider, "monotonic", side_effect=[0.0, 1.0, 2.0, 2.0]):
        for _ in range(3):
            decision_provider._log_refusal("gemini_decision", 401, "authentication", "API key not valid")
        decision_provider._log_refusal("gemini_decision", 429, "rate_limited", "")
    assert [record.args[1] for record in _warnings(caplog)] == [401, 429]
    assert sum("answered HTTP 401" in record.getMessage() for record in caplog.records) == 3


def test_a_refusal_warns_again_after_the_window(caplog):
    window = decision_provider._REFUSAL_WARNING_SECONDS
    with patch.dict(_WARNED, clear=True), patch.object(decision_provider, "monotonic", side_effect=[0.0, window + 1]):
        decision_provider._log_refusal("gemini_decision", 401, "authentication", "")
        decision_provider._log_refusal("gemini_decision", 401, "authentication", "")
    assert len(_warnings(caplog)) == 2


def test_a_credential_across_the_clip_is_masked_before_the_cut():
    lead = "x " * ((AGENT_CHAT_PROVIDER_DETAIL_CHARS - 20) // 2)
    for token, part in (("phx_" + "a" * 64, "phx_aaaa"), ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0." + "s" * 40, "eyJhbGci")):
        detail = provider_error_detail(json.dumps({"error": {"message": f"{lead}key {token} was refused"}}))
        assert len(detail) <= AGENT_CHAT_PROVIDER_DETAIL_CHARS
        assert part not in detail
