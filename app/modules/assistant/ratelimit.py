"""个人知识助手滑动窗口限流器：进程内按 key 计数。

单进程约束（Global Constraints）：与 store.py 相同，计数状态仅存在于本进程内存，
多 worker 部署时各进程独立计数，不共享限流额度。
"""

import threading
import time
from collections import deque

from app.core.config import Settings


class SlidingWindowLimiter:
    """滑动窗口限流：每个 key 维护窗口内请求时间戳队列。

    - max_requests <= 0 时恒放行（视为关闭限流）。
    - check 时清理窗口外时间戳（ts <= now - window 视为过期）；key 本身不删除，
      常驻进程内存直至进程结束。
    - 使用 time.monotonic() 单调时钟，不受系统时间调整影响。
    """

    def __init__(self, window_seconds: int, max_requests: int):
        self._window = window_seconds
        self._max = max_requests
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> bool:
        """窗口内请求数未达上限则记录并放行，返回 True；否则返回 False。"""
        if self._max <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self._window
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if len(hits) >= self._max:
                return False
            hits.append(now)
            return True


_limiters: dict[tuple[int, int], SlidingWindowLimiter] = {}


def get_limiter(settings: Settings) -> SlidingWindowLimiter:
    """按 (window_seconds, max_requests) 缓存复用限流器实例。"""
    key = (
        settings.assistant_rate_limit_window_seconds,
        settings.assistant_rate_limit_max_requests,
    )
    limiter = _limiters.get(key)
    if limiter is None:
        limiter = SlidingWindowLimiter(window_seconds=key[0], max_requests=key[1])
        _limiters[key] = limiter
    return limiter
