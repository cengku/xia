"""共享 HTTP 客户端与平台限流。"""
import asyncio
import time

import httpx

from ..config import UA_MOBILE, get_settings

_client: httpx.AsyncClient | None = None


def get_client() -> httpx.AsyncClient:
    """全局复用连接池。上游都是同一批 CDN / API 域名，复用能省掉大量 TLS 握手。"""
    global _client
    if _client is None:
        s = get_settings()
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(s.http_timeout, connect=10.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=64, max_keepalive_connections=24),
            headers={
                "User-Agent": UA_MOBILE,
                "Accept-Language": "zh-CN,zh;q=0.9",
            },
        )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


class Interval:
    """按平台的最小请求间隔。小红书并发高了会直接 461，这里做串行节流。"""

    def __init__(self, interval: float):
        self.interval = interval
        self._lock = asyncio.Lock()
        self._last = 0.0

    async def __aenter__(self):
        await self._lock.acquire()
        wait = self._last + self.interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self._last = time.monotonic()

    async def __aexit__(self, *exc):
        self._lock.release()


_douyin_gate = Interval(get_settings().douyin_min_interval)
_xhs_gate = Interval(get_settings().xhs_min_interval)


def gate(platform: str) -> Interval:
    return _xhs_gate if platform == "xhs" else _douyin_gate
