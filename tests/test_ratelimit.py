import pytest

from app.core.ratelimit import AuthLimits, SlidingWindow, client_ip


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit_then_blocks():
    clock = Clock()
    w = SlidingWindow(3, 60, clock=clock)
    assert [w.hit("a") for _ in range(3)] == [None, None, None]
    assert w.hit("a") == 60
    assert w.retry_after("a") == 60


def test_blocked_hits_are_not_counted():
    clock = Clock()
    w = SlidingWindow(2, 60, clock=clock)
    w.hit("a")
    clock.now += 30
    w.hit("a")
    for _ in range(5):
        assert w.hit("a") is not None
    # Only the first allowed hit has to expire, not the refused ones.
    clock.now += 30
    assert w.hit("a") is None


def test_wait_counts_down_and_opens_exactly_at_the_window_edge():
    clock = Clock()
    w = SlidingWindow(1, 60, clock=clock)
    w.hit("a")
    clock.now += 59.2
    assert w.retry_after("a") == 1
    clock.now += 0.8
    assert w.retry_after("a") is None


def test_wait_is_for_the_oldest_event_still_holding_the_limit():
    clock = Clock()
    w = SlidingWindow(2, 100, clock=clock)
    w.hit("a")
    clock.now += 40
    w.hit("a")
    assert w.retry_after("a") == 60
    clock.now += 60
    assert w.retry_after("a") is None
    w.hit("a")
    assert w.retry_after("a") == 40


def test_keys_are_counted_separately_and_reset_clears_one():
    w = SlidingWindow(1, 60, clock=Clock())
    w.hit("a")
    assert w.hit("b") is None
    assert w.retry_after("a") is not None
    w.reset("a")
    assert w.retry_after("a") is None
    assert w.retry_after("b") is not None


def test_record_and_retry_after_count_separately():
    w = SlidingWindow(2, 60, clock=Clock())
    assert w.retry_after("a") is None
    assert w.retry_after("a") is None  # checking counts nothing
    w.record("a")
    w.record("a")
    assert w.retry_after("a") == 60


def test_expired_keys_are_forgotten():
    clock = Clock()
    w = SlidingWindow(1, 10, clock=clock)
    w.hit("a")
    clock.now += 10
    assert w.retry_after("a") is None
    assert len(w) == 0


def test_memory_is_bounded():
    w = SlidingWindow(1, 60, clock=Clock(), max_keys=3)
    for key in "abcde":
        w.hit(key)
    assert len(w) == 3
    assert w.retry_after("a") is None  # the oldest keys were dropped
    assert w.retry_after("e") is not None


def test_no_limit_never_blocks_and_stores_nothing():
    w = SlidingWindow(None, 60, clock=Clock())
    for _ in range(1000):
        assert w.hit("a") is None
        w.record("a")
    assert w.retry_after("a") is None
    assert len(w) == 0


def test_off_limits_never_block():
    limits = AuthLimits.off()
    for window in (limits.register_per_ip, limits.login_per_ip, limits.failures_per_email):
        for _ in range(100):
            assert window.hit("x") is None


def test_default_limits_block_eventually():
    limits = AuthLimits.default(clock=Clock())
    for window in (limits.register_per_ip, limits.login_per_ip, limits.failures_per_email):
        results = [window.hit("x") for _ in range(window.limit + 1)]
        assert results[:-1] == [None] * window.limit
        assert results[-1] is not None


@pytest.mark.parametrize("limit, window, max_keys", [(0, 60, 1), (1, 0, 1), (1, 60, 0)])
def test_bad_settings_are_refused(limit, window, max_keys):
    with pytest.raises(ValueError):
        SlidingWindow(limit, window, max_keys=max_keys)


@pytest.mark.parametrize(
    "header, hops, expected",
    [
        (None, 0, "10.0.0.1"),
        (None, 1, "10.0.0.1"),
        ("203.0.113.5", 0, "10.0.0.1"),
        ("203.0.113.5", 1, "203.0.113.5"),
        # A client can write anything on the left; only the trusted proxy's entry counts.
        ("1.2.3.4, 203.0.113.5", 1, "203.0.113.5"),
        ("1.2.3.4, 203.0.113.5, 198.51.100.7", 2, "203.0.113.5"),
        (" 203.0.113.5 ,", 1, "203.0.113.5"),
        ("203.0.113.5", 2, "10.0.0.1"),  # fewer entries than proxies: fall back to the peer
        ("", 1, "10.0.0.1"),
    ],
)
def test_client_ip(header, hops, expected):
    headers = {} if header is None else {"x-forwarded-for": header}
    assert client_ip(headers, "10.0.0.1", hops) == expected


def test_client_ip_without_a_peer():
    assert client_ip({}, None, 0) == "unknown"


def test_wait_when_more_events_were_recorded_than_the_limit():
    clock = Clock()
    w = SlidingWindow(2, 100, clock=clock)
    for step in (0, 40, 30):
        clock.now += step
        w.record("a")
    # Blocked until only one event is left in the window: the one at +40 has to go.
    assert w.retry_after("a") == 70
