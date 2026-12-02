from bytoshelper.rate_limit import SlidingWindowLimiter


def test_allows_up_to_the_limit_then_blocks():
    limiter = SlidingWindowLimiter(default_limit=2, window_seconds=60)
    first = limiter.check("user")
    second = limiter.check("user")
    third = limiter.check("user")
    assert first.allowed and first.remaining == 1
    assert second.allowed and second.remaining == 0
    assert not third.allowed
    assert third.retry_after > 0


def test_per_user_limit_override():
    limiter = SlidingWindowLimiter(default_limit=10, window_seconds=60)
    assert limiter.check("other", limit=1).allowed
    assert not limiter.check("other", limit=1).allowed
    assert limiter.check("someone-else", limit=1).allowed
