"""RateLimiter: sliding window, burst ceiling, per-access-key isolation and batch charging."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from custom_components.phoenix_mcp.rate_limiter import (
    WINDOW_SECONDS,
    RateLimitResult,
    RateLimiter,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _rl() -> RateLimiter:
    return RateLimiter()


def _check(rl: RateLimiter, access_key_id: str = "tok", requests: int = 5, burst: int = 3) -> RateLimitResult:
    return rl.check(access_key_id, rate_limit_requests=requests, rate_limit_burst=burst)


def _make_times(start: float, count: int, step: float = 0.5) -> list[float]:
    return [start + i * step for i in range(count)]


# ---------------------------------------------------------------------------
# Disabled rate limiting
# ---------------------------------------------------------------------------


class TestDisabled:
    def test_zero_requests_always_allowed(self):
        rl = _rl()
        result = rl.check("tok", rate_limit_requests=0, rate_limit_burst=0)
        assert result.allowed is True

    def test_zero_requests_rate_limiting_not_enabled(self):
        rl = _rl()
        result = rl.check("tok", rate_limit_requests=0, rate_limit_burst=0)
        assert result.rate_limiting_enabled is False

    def test_zero_requests_always_allowed_repeatedly(self):
        rl = _rl()
        for _ in range(200):
            result = rl.check("tok", rate_limit_requests=0, rate_limit_burst=0)
            assert result.allowed is True

    def test_zero_requests_no_window_created(self):
        rl = _rl()
        rl.check("tok", rate_limit_requests=0, rate_limit_burst=0)
        assert rl.active_access_key_count() == 0


# ---------------------------------------------------------------------------
# Allowed requests and header values
# ---------------------------------------------------------------------------


class TestAllowedRequests:
    def test_first_request_allowed(self):
        rl = _rl()
        result = _check(rl, requests=5, burst=3)
        assert result.allowed is True

    def test_rate_limiting_enabled_flag(self):
        rl = _rl()
        result = _check(rl, requests=5, burst=3)
        assert result.rate_limiting_enabled is True

    def test_limit_header_matches_configured_requests(self):
        rl = _rl()
        result = _check(rl, requests=10, burst=5)
        assert result.limit == 10

    def test_remaining_decrements_with_each_request(self):
        rl = _rl()
        for expected in [4, 3, 2, 1, 0]:
            result = _check(rl, requests=5, burst=10)
            assert result.allowed is True
            assert result.remaining == expected

    def test_remaining_is_zero_on_last_allowed_request(self):
        rl = _rl()
        for _ in range(4):
            _check(rl, requests=5, burst=10)
        result = _check(rl, requests=5, burst=10)
        assert result.allowed is True
        assert result.remaining == 0

    def test_reset_is_future_epoch_second(self):
        import time
        rl = _rl()
        now = time.time()
        result = _check(rl, requests=5, burst=10)
        assert result.reset >= int(now + WINDOW_SECONDS - 1)
        assert result.reset <= int(now + WINDOW_SECONDS + 1)

    def test_reset_based_on_oldest_entry(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            _check(rl, requests=5, burst=10)
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 10), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 10):
            result = _check(rl, requests=5, burst=10)
        assert result.reset == int(t0 + WINDOW_SECONDS)


# ---------------------------------------------------------------------------
# Sliding window limit
# ---------------------------------------------------------------------------


class TestSlidingWindow:
    def test_at_limit_denied(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                result = _check(rl, requests=5, burst=10)
                assert result.allowed is True
            result = _check(rl, requests=5, burst=10)
            assert result.allowed is False

    def test_denied_remaining_is_zero(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
            result = _check(rl, requests=5, burst=10)
        assert result.remaining == 0

    def test_denied_does_not_increment_window(self):
        """A denied request must not be recorded in the window."""
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
            # This should be denied and NOT recorded
            _check(rl, requests=5, burst=10)
            _check(rl, requests=5, burst=10)
        # Window size must still be exactly 5 (the original allowed requests)
        assert len(rl._windows["tok"]) == 5

    def test_window_expiry_allows_new_requests(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
            denied = _check(rl, requests=5, burst=10)
            assert denied.allowed is False
        # Advance 61 seconds - all entries have expired
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 61), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 61):
            result = _check(rl, requests=5, burst=10)
            assert result.allowed is True

    def test_partial_window_expiry(self):
        """Entries older than 60 s expire; newer ones remain counted."""
        t0 = 1_000_000.0
        rl = _rl()
        # Make 3 requests at t0
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(3):
                _check(rl, requests=5, burst=10)
        # Make 2 more requests at t0+30 (within window)
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 30), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 30):
            for _ in range(2):
                _check(rl, requests=5, burst=10)
        # At t0+61 the first 3 have expired, leaving 2; 3 more should be allowed
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 61), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 61):
            for _ in range(3):
                result = _check(rl, requests=5, burst=10)
                assert result.allowed is True

    def test_retry_after_on_window_denial(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 10), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 10):
            result = _check(rl, requests=5, burst=10)
        assert result.allowed is False
        # Oldest entry is at t0, window expires at t0+60, now is t0+10, so retry_after = 50
        assert result.retry_after == 50

    def test_retry_after_minimum_is_one(self):
        """retry_after must be at least 1 even if the calculation rounds to 0."""
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
        # At t0+59.999 the retry is < 1 s; must still return 1
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 59.999), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 59.999):
            result = _check(rl, requests=5, burst=10)
        assert result.retry_after >= 1

    def test_reset_time_on_denial(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
            result = _check(rl, requests=5, burst=10)
        assert result.reset == int(t0 + WINDOW_SECONDS)

    def test_single_request_limit_enforced(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            first = rl.check("tok", rate_limit_requests=1, rate_limit_burst=10)
            second = rl.check("tok", rate_limit_requests=1, rate_limit_burst=10)
        assert first.allowed is True
        assert second.allowed is False


# ---------------------------------------------------------------------------
# Burst limit
# ---------------------------------------------------------------------------


class TestBurstLimit:
    def test_burst_exceeded_denied(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(3):
                r = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
                assert r.allowed is True
            result = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            assert result.allowed is False

    def test_burst_denial_does_not_increment_window(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(3):
                rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
        assert len(rl._windows["tok"]) == 3

    def test_burst_window_expiry_allows_new_requests(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(3):
                rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            denied = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            assert denied.allowed is False
        # Advance just over 1 second; burst window has cleared
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 1.001), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 1.001):
            result = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            assert result.allowed is True

    def test_burst_zero_disables_burst_check(self):
        """burst=0 means no burst limiting; only the 60s window applies."""
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(10):
                result = rl.check("tok", rate_limit_requests=100, rate_limit_burst=0)
                assert result.allowed is True

    def test_burst_retry_after_is_at_most_one_second(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(3):
                rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            result = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
        # Oldest burst entry is at t0; retry after = ceil(t0 + 1 - t0) = 1
        assert result.allowed is False
        assert result.retry_after == 1

    def test_burst_allowed_after_some_entries_age_out(self):
        """Once older burst entries leave the 1 s window, new requests are allowed."""
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(2):
                rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 0.5), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 0.5):
            rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            denied = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            assert denied.allowed is False
        # Advance 1.1 s from t0; the two entries at t0 have aged out of burst window
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 1.1), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 1.1):
            result = rl.check("tok", rate_limit_requests=100, rate_limit_burst=3)
            assert result.allowed is True

    def test_sliding_window_still_enforced_when_burst_passes(self):
        """Both checks must be active simultaneously."""
        t0 = 1_000_000.0
        rl = _rl()
        # Fill the 60 s window completely (spread across time so burst doesn't trigger)
        for i in range(5):
            with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + i * 5), \
                 patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + i * 5):
                rl.check("tok", rate_limit_requests=5, rate_limit_burst=3)
        # Now at t0+25 there's only 1 request in the last second, but the 60 s window is full
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0 + 25), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0 + 25):
            result = rl.check("tok", rate_limit_requests=5, rate_limit_burst=3)
            assert result.allowed is False


# ---------------------------------------------------------------------------
# destroy() and destroy_all()
# ---------------------------------------------------------------------------


class TestDestroy:
    def test_destroy_clears_single_access_key_state(self):
        rl = _rl()
        _check(rl, "tok1", requests=5, burst=10)
        _check(rl, "tok2", requests=5, burst=10)
        rl.destroy("tok1")
        assert "tok1" not in rl._windows
        assert "tok2" in rl._windows

    def test_destroy_resets_counter_for_that_access_key(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
            denied = _check(rl, requests=5, burst=10)
            assert denied.allowed is False
        rl.destroy("tok")
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            result = _check(rl, requests=5, burst=10)
            assert result.allowed is True

    def test_destroy_nonexistent_access_key_no_error(self):
        rl = _rl()
        rl.destroy("no-such-access-key")

    def test_destroy_all_clears_all_access_keys(self):
        rl = _rl()
        for name in ["t1", "t2", "t3"]:
            _check(rl, name, requests=5, burst=10)
        assert rl.active_access_key_count() == 3
        rl.destroy_all()
        assert rl.active_access_key_count() == 0

    def test_destroy_all_allows_requests_again(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, requests=5, burst=10)
        rl.destroy_all()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            result = _check(rl, requests=5, burst=10)
            assert result.allowed is True


# ---------------------------------------------------------------------------
# Multiple access keys are independent
# ---------------------------------------------------------------------------


class TestAccessKeyIsolation:
    def test_exhausting_one_access_key_does_not_affect_another(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(5):
                _check(rl, "tok1", requests=5, burst=10)
            denied = _check(rl, "tok1", requests=5, burst=10)
            allowed = _check(rl, "tok2", requests=5, burst=10)
        assert denied.allowed is False
        assert allowed.allowed is True

    def test_different_limits_per_access_key(self):
        t0 = 1_000_000.0
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.time", return_value=t0), \
             patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=t0):
            for _ in range(3):
                rl.check("tok_small", rate_limit_requests=3, rate_limit_burst=10)
            denied = rl.check("tok_small", rate_limit_requests=3, rate_limit_burst=10)
            allowed = rl.check("tok_large", rate_limit_requests=100, rate_limit_burst=10)
        assert denied.allowed is False
        assert allowed.allowed is True

    def test_active_access_key_count_tracks_correctly(self):
        rl = _rl()
        assert rl.active_access_key_count() == 0
        _check(rl, "tok1", requests=5, burst=10)
        assert rl.active_access_key_count() == 1
        _check(rl, "tok2", requests=5, burst=10)
        assert rl.active_access_key_count() == 2
        rl.destroy("tok1")
        assert rl.active_access_key_count() == 1


# ---------------------------------------------------------------------------
# RateLimitResult dataclass
# ---------------------------------------------------------------------------


class TestRateLimitResult:
    def test_allowed_result_fields(self):
        result = RateLimitResult(
            allowed=True,
            rate_limiting_enabled=True,
            limit=60,
            remaining=59,
            reset=1_000_060,
            retry_after=0,
        )
        assert result.allowed is True
        assert result.limit == 60
        assert result.remaining == 59

    def test_denied_result_fields(self):
        result = RateLimitResult(
            allowed=False,
            rate_limiting_enabled=True,
            limit=60,
            remaining=0,
            reset=1_000_060,
            retry_after=30,
        )
        assert result.allowed is False
        assert result.retry_after == 30

    def test_disabled_result(self):
        result = RateLimitResult(allowed=True, rate_limiting_enabled=False)
        assert result.allowed is True
        assert result.rate_limiting_enabled is False
        assert result.limit == 0


# --- batch accounting ---------------------------------------------------------


class TestChargeBatch:
    """A JSON-RPC batch is one HTTP request carrying up to MAX_BATCH_ITEMS calls.

    check() charges it once, so an access key on a 60/min limit could issue thousands of
    tool calls a minute by batching. The items are the work, so charge_batch must
    count the items AND refuse when the ceiling would be exceeded: charging without
    refusing lets every item run before throttling begins.
    """

    def test_a_batch_spends_one_unit_per_item(self):
        limiter = RateLimiter()
        assert limiter.check("t1", 60, 0).allowed  # the request itself

        assert limiter.charge_batch("t1", 60, 0, 49).allowed  # a 50-item batch

        # The batch spent 50 and this check spends one more: 9 left, not 58.
        assert limiter.check("t1", 60, 0).remaining == 9

    def test_a_batch_over_the_ceiling_is_refused_outright(self):
        # A 50-item batch under a limit of 10 must be refused outright, not executed
        # and then throttled: that would run 40 operations past the operator's
        # ceiling. Nothing has been dispatched yet, so refusing is clean.
        limiter = RateLimiter()
        assert limiter.check("t1", 10, 0).allowed

        result = limiter.charge_batch("t1", 10, 0, 49)

        assert result.allowed is False
        assert result.retry_after >= 1
        # Refused means not charged: the window still holds only the request.
        assert len(limiter._windows["t1"]) == 1

    @pytest.mark.parametrize(("earlier", "items"), [(30, 40), (59, 2), (10, 60)])
    def test_the_wait_a_refused_batch_is_given_is_long_enough(self, earlier, items):
        """One request at 0 s and more at 50 s: waiting for the oldest alone would refuse the batch again."""
        limiter = RateLimiter()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic") as now:
            now.return_value = 1000.0
            assert limiter.check("t1", 60, 0).allowed
            now.return_value = 1050.0
            for _ in range(earlier - 1):
                assert limiter.check("t1", 60, 0).allowed
            assert limiter.check("t1", 60, 0).allowed  # the batch's own request
            refused = limiter.charge_batch("t1", 60, 0, items - 1)
            assert not refused.allowed
            now.return_value += refused.retry_after
            assert limiter.check("t1", 60, 0).allowed
            assert limiter.charge_batch("t1", 60, 0, items - 1).allowed

    def test_a_batch_needing_one_place_waits_for_the_oldest_request_only(self):
        limiter = RateLimiter()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic") as now:
            now.return_value = 1000.0
            assert limiter.check("t1", 10, 0).allowed
            assert limiter.check("t1", 10, 0).allowed
            now.return_value = 1050.0
            for _ in range(7):
                assert limiter.check("t1", 10, 0).allowed
            refused = limiter.charge_batch("t1", 10, 0, 2)
        assert not refused.allowed and refused.retry_after == 10

    def test_a_batch_that_exactly_fits_is_allowed(self):
        # Boundary: the request plus its items equal the limit precisely.
        limiter = RateLimiter()
        assert limiter.check("t1", 10, 0).allowed
        assert limiter.charge_batch("t1", 10, 0, 9).allowed
        assert limiter.check("t1", 10, 0).allowed is False

    def test_one_more_than_fits_is_refused(self):
        limiter = RateLimiter()
        assert limiter.check("t1", 10, 0).allowed
        assert limiter.charge_batch("t1", 10, 0, 10).allowed is False

    def test_disabled_rate_limiting_is_untouched(self):
        limiter = RateLimiter()
        result = limiter.charge_batch("t1", 0, 0, 49)
        assert result.allowed is True
        assert result.rate_limiting_enabled is False
        assert "t1" not in limiter._windows

    def test_zero_extra_is_allowed_and_charges_nothing(self):
        # A one-item batch charges nothing further: check() already covered it.
        limiter = RateLimiter()
        limiter.check("t1", 60, 0)
        before = len(limiter._windows["t1"])
        assert limiter.charge_batch("t1", 60, 0, 0).allowed
        assert len(limiter._windows["t1"]) == before

    def test_a_batch_over_the_burst_ceiling_is_refused(self):
        """Burst is the setting that exists to stop exactly this shape.

        A batch lands in one instant, so its whole cost falls inside a single burst
        window. Checking only the minute limit would admit a 50-item batch at 60/min
        with burst 10/sec, exceeding the per-second ceiling fivefold.
        """
        limiter = RateLimiter()
        assert limiter.check("t1", 60, 10).allowed

        result = limiter.charge_batch("t1", 60, 10, 49)

        assert result.allowed is False
        assert result.retry_after >= 1
        assert len(limiter._windows["t1"]) == 1  # refused means not charged

    def test_a_batch_within_both_ceilings_is_allowed(self):
        limiter = RateLimiter()
        assert limiter.check("t1", 60, 10).allowed
        assert limiter.charge_batch("t1", 60, 10, 9).allowed

    def test_burst_of_zero_means_unlimited_burst(self):
        # 0 disables the burst check everywhere else in this class; a batch must
        # not invent a ceiling the operator did not set.
        limiter = RateLimiter()
        assert limiter.check("t1", 60, 0).allowed
        assert limiter.charge_batch("t1", 60, 0, 49).allowed

    def test_the_returned_result_describes_the_batch_not_the_request(self):
        # The caller puts this in its response headers. The result from check() was
        # computed before the items were charged, so it would report a budget the
        # access key no longer has (59 of 60 remaining after spending 50).
        limiter = RateLimiter()
        limiter.check("t1", 60, 0)
        result = limiter.charge_batch("t1", 60, 0, 49)
        assert result.remaining == 10


# ---------------------------------------------------------------------------
# Handshake messages: the minute's ceiling, never the burst
# ---------------------------------------------------------------------------


class TestHandshakeExemption:
    def test_handshake_traffic_never_fills_the_burst(self):
        """A client opening several sessions at once sends many handshake messages in one second."""
        rl = _rl()
        for _ in range(5):
            assert rl.check("tok", rate_limit_requests=60, rate_limit_burst=3, burst=False).allowed
        assert _check(rl, requests=60, burst=3).allowed

    def test_handshake_traffic_still_counts_toward_the_minute(self):
        rl = _rl()
        for _ in range(4):
            assert rl.check("tok", rate_limit_requests=5, rate_limit_burst=10, burst=False).allowed
        assert rl.check("tok", rate_limit_requests=5, rate_limit_burst=10).allowed
        refused = rl.check("tok", rate_limit_requests=5, rate_limit_burst=10, burst=False)
        assert refused.allowed is False and refused.retry_after > 0
        assert rl.charge_batch("tok", 5, 10, 1).allowed is False

    def test_a_request_known_only_after_parsing_takes_the_burst_then(self):
        rl = _rl()
        first = rl.check("tok", rate_limit_requests=60, rate_limit_burst=1, burst=False)
        assert rl.charge_burst("tok", 60, 1, first.stamp).allowed
        second = rl.check("tok", rate_limit_requests=60, rate_limit_burst=1, burst=False)
        refused = rl.charge_burst("tok", 60, 1, second.stamp)
        assert refused.allowed is False and refused.retry_after >= 1
        # A refused request is recorded nowhere, as check records nothing it refuses.
        assert len(rl._windows["tok"]) == 1 and len(rl._quiet["tok"]) == 0

    def test_charging_the_burst_for_a_vanished_entry_charges_it_afresh(self):
        rl = _rl()
        stamp = rl.check("tok", rate_limit_requests=60, rate_limit_burst=3, burst=False).stamp
        rl.destroy("tok")
        assert rl.charge_burst("tok", 60, 3, stamp).allowed
        assert len(rl._windows["tok"]) == 1
        assert rl.charge_burst("tok", 0, 0, None).rate_limiting_enabled is False

    def test_destroy_clears_the_handshake_record(self):
        rl = _rl()
        rl.check("tok", rate_limit_requests=5, rate_limit_burst=3, burst=False)
        rl.destroy_all()
        assert rl._quiet == {}

    def test_handshake_entries_expire_with_the_window(self):
        rl = _rl()
        with patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=1000.0):
            for _ in range(5):
                rl.check("tok", rate_limit_requests=5, rate_limit_burst=3, burst=False)
        with patch("custom_components.phoenix_mcp.rate_limiter.time.monotonic", return_value=1000.0 + WINDOW_SECONDS + 1):
            assert _check(rl).allowed
