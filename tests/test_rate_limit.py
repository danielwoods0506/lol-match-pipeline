from lolpipe.ingest.rate_limit import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def test_short_window_blocks_until_free():
    clock = FakeClock()
    limiter = RateLimiter([(2, 1.0)], clock=clock, sleep=clock.sleep, safety_margin=0)
    limiter.acquire()
    limiter.acquire()
    assert clock.sleeps == []
    limiter.acquire()  # third request in the same second must wait ~1s
    assert clock.sleeps == [1.0]


def test_long_window_is_respected():
    clock = FakeClock()
    limiter = RateLimiter([(20, 1.0), (100, 120.0)], clock=clock, sleep=clock.sleep,
                          safety_margin=0)
    for _ in range(101):
        limiter.acquire()
    # 100 requests fit in 120s only after waiting out the long window for the 101st
    assert clock.now >= 120.0


def test_pause_sleeps_for_retry_after():
    clock = FakeClock()
    limiter = RateLimiter(clock=clock, sleep=clock.sleep)
    limiter.pause(7)
    assert clock.sleeps == [7]
