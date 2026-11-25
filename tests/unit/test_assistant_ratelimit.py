import app.modules.assistant.ratelimit as rl


def test_allows_up_to_limit_then_blocks(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rl.time, "monotonic", lambda: now[0])
    lim = rl.SlidingWindowLimiter(window_seconds=300, max_requests=2)
    assert lim.check("ip1") and lim.check("ip1")
    assert not lim.check("ip1")
    assert lim.check("ip2")  # 不同 key 互不影响


def test_window_expiry_restores(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rl.time, "monotonic", lambda: now[0])
    lim = rl.SlidingWindowLimiter(300, 1)
    assert lim.check("ip1") and not lim.check("ip1")
    now[0] = 1301.0
    assert lim.check("ip1")


def test_zero_disables():
    lim = rl.SlidingWindowLimiter(300, 0)
    assert all(lim.check("ip") for _ in range(50))
