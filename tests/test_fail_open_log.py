"""The fail-open warning and the suite's guard on it.

log_fail_open warns once per site and exception type in a window and logs repeats at
debug, so a lasting failure on a per-call read does not fill the log. The autouse guard in
conftest.py fails a test that falls back unmarked, refuses a fail_open mark without a
reason or set on a module or class, and keeps the records caplog.clear() drops.
"""

from __future__ import annotations

import logging

import pytest

from custom_components.phoenix_mcp import helpers
from custom_components.phoenix_mcp.helpers import FAIL_OPEN_MARKER, log_fail_open

_LOGGER = logging.getLogger("custom_components.phoenix_mcp.fail_open_probe")


def _fallbacks(caplog: pytest.LogCaptureFixture) -> list[tuple[int, str]]:
    return [(record.levelno, record.getMessage()) for record in caplog.records
            if record.getMessage().startswith(FAIL_OPEN_MARKER)]


@pytest.mark.fail_open("a probe site that fails repeatedly")
def test_a_site_warns_once_per_exception_type_and_logs_repeats_at_debug(caplog):
    caplog.set_level(logging.DEBUG, logger=_LOGGER.name)
    for _ in range(3):
        log_fail_open(_LOGGER, "the probe read failed", RuntimeError("secret text"))
    log_fail_open(_LOGGER, "the probe read failed", KeyError("x"))
    log_fail_open(_LOGGER, "another probe read failed", RuntimeError("x"))

    assert [level for level, _ in _fallbacks(caplog)] == [
        logging.WARNING, logging.DEBUG, logging.DEBUG, logging.WARNING, logging.WARNING]
    assert _fallbacks(caplog)[0][1] == f"{FAIL_OPEN_MARKER}: the probe read failed (RuntimeError)"
    assert "secret text" not in caplog.text


@pytest.mark.fail_open("a probe site that fails after its window")
def test_a_site_warns_again_once_its_window_has_passed(caplog, monkeypatch):
    monkeypatch.setattr(helpers, "_FAIL_OPEN_REPEAT_SECONDS", 0)
    log_fail_open(_LOGGER, "the probe read failed", RuntimeError())
    log_fail_open(_LOGGER, "the probe read failed", RuntimeError())

    assert [level for level, _ in _fallbacks(caplog)] == [logging.WARNING, logging.WARNING]


@pytest.mark.fail_open("probe sites past the remembered limit")
def test_the_remembered_sites_stay_bounded(monkeypatch):
    monkeypatch.setattr(helpers, "_FAIL_OPEN_SITES_MAX", 2)
    for index in range(5):
        log_fail_open(_LOGGER, f"probe read {index} failed", RuntimeError())

    assert 0 < len(helpers._fail_open_warned) <= 2


@pytest.mark.fail_open("a fallback logged before caplog is cleared")
def test_the_guard_keeps_a_fallback_that_caplog_cleared(caplog):
    # The guard fails a marked test that logged no fallback, so this passes only if the
    # guard still has the record after caplog.clear().
    log_fail_open(_LOGGER, "the probe read failed", RuntimeError())
    caplog.clear()


@pytest.mark.xfail(raises=pytest.fail.Exception, strict=True, reason="a mark with no reason is refused")
@pytest.mark.fail_open
def test_a_fail_open_mark_without_a_reason_is_refused():
    log_fail_open(_LOGGER, "the probe read failed", RuntimeError())


@pytest.mark.xfail(raises=pytest.fail.Exception, strict=True, reason="a one-word reason is refused")
@pytest.mark.fail_open("because")
def test_a_fail_open_mark_with_a_one_word_reason_is_refused():
    log_fail_open(_LOGGER, "the probe read failed", RuntimeError())


@pytest.mark.fail_open("a class-wide mark that must be refused")
class TestAClassWideFailOpenMark:
    """A mark on the class would exempt every test in it."""

    @pytest.mark.xfail(raises=pytest.fail.Exception, strict=True, reason="a class-wide mark is refused")
    def test_is_refused(self):
        log_fail_open(_LOGGER, "the probe read failed", RuntimeError())
