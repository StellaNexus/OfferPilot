"""鉴权与限流。

公网暴露一个会调用大模型的服务，必须有这两道闸：
1. 访问口令（X-API-Token）：挡住白嫖和误扫；
2. 滑动窗口限流：挡住脚本刷接口把你的 API 额度烧光。

口令为空时视为本机开发模式，不做校验（README 里已写明风险）。
"""
from __future__ import annotations

import hmac
import threading
import time
from collections import deque

from fastapi import HTTPException, Request

from app.config import load as load_settings


class SlidingWindow:
    """按 key 维护时间窗口内的事件数量，纯内存实现。"""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            bucket = self._events.setdefault(key, deque())
            while bucket and now - bucket[0] > window:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


LIMITER = SlidingWindow()


def client_key(request: Request) -> str:
    token = request.headers.get("x-api-token", "")
    if token:
        return "token:" + token[:48]
    return "ip:" + (request.client.host if request.client else "unknown")


def require_token(request: Request) -> None:
    settings = load_settings()
    if not settings.access_token:
        return
    provided = request.headers.get("x-api-token", "")
    if not hmac.compare_digest(provided, settings.access_token):
        raise HTTPException(status_code=401, detail="访问口令无效")


def check_rate(request: Request) -> None:
    settings = load_settings()
    allowed, retry_after = LIMITER.allow(client_key(request), settings.rate_limit, settings.rate_window)
    if not allowed:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试",
                            headers={"Retry-After": str(retry_after)})
