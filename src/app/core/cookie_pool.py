"""Cookie 池：游客态铸造、缓存、健康标记。

抖音 web 端有 Argus 挑战（缺 UIFID 会直接 403），必须让真实浏览器跑完 JS 才能拿到；
小红书访问首页即可拿到 a1。因此这里用 Playwright 按需铸造，结果落盘复用 12 小时。

设计成「同步取快照 + 后台补铸」：
请求线程永远不会被铸造阻塞——没有 cookie 时先走分享页通道，下一次请求就有值了。
"""
import asyncio
import json
import logging
import time
from pathlib import Path

from ..config import UA_DESKTOP, get_settings

log = logging.getLogger("cookie_pool")

HOME = {
    "douyin": "https://www.douyin.com/",
    "xhs": "https://www.xiaohongshu.com/explore",
}
COOKIE_TTL = 12 * 3600


def _store_path() -> Path:
    return get_settings().data_dir / "cookies.json"


class CookiePool:
    def __init__(self) -> None:
        self._snapshot: dict[str, dict] = {}
        self._minting: dict[str, bool] = {}
        self._loaded = False
        self._fail: dict[str, int] = {}

    # ---------- 读取 ----------
    def _load(self) -> None:
        self._loaded = True
        path = _store_path()
        if not path.exists():
            return
        try:
            self._snapshot = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            self._snapshot = {}

    def nowait(self, platform: str) -> str:
        """同步返回可用 cookie；没有则触发后台铸造并返回空串。"""
        configured = getattr(get_settings(), f"{platform}_cookie", "")
        if configured:
            return configured

        if not self._loaded:
            self._load()

        entry = self._snapshot.get(platform) or {}
        if entry.get("cookie") and time.time() - entry.get("ts", 0) < COOKIE_TTL:
            return entry["cookie"]

        self._spawn_mint(platform)
        return ""

    def status(self) -> dict:
        if not self._loaded:
            self._load()
        return {
            p: {
                "ready": bool(e.get("cookie")),
                "age": int(time.time() - e.get("ts", 0)) if e else None,
                "fails": self._fail.get(p, 0),
            }
            for p, e in self._snapshot.items()
        }

    def mark_bad(self, platform: str) -> None:
        self._fail[platform] = self._fail.get(platform, 0) + 1
        entry = self._snapshot.get(platform)
        if entry and self._fail[platform] >= 3:
            log.warning("%s cookie 连续失败 %d 次，下次请求将重新铸造", platform, self._fail[platform])
            entry["ts"] = 0

    # ---------- 铸造 ----------
    def _spawn_mint(self, platform: str) -> None:
        if self._minting.get(platform):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._minting[platform] = True
        loop.create_task(self._mint(platform))

    async def _mint(self, platform: str) -> None:
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            log.info("未安装 playwright，跳过 %s 的 cookie 铸造", platform)
            self._minting[platform] = False
            return

        cookie = ""
        try:
            from playwright.async_api import async_playwright

            from ..utils.browser import launch_browser, new_context

            async with async_playwright() as p:
                browser = await launch_browser(p)
                context = await new_context(browser, UA_DESKTOP)
                page = await context.new_page()
                await page.goto(HOME[platform], wait_until="domcontentloaded", timeout=45000)
                # 等 JS 挑战跑完，cookie 落地
                await page.wait_for_timeout(4000)
                cookies = await context.cookies()
                cookie = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
                await browser.close()
        except Exception as exc:  # noqa: BLE001
            log.warning("%s cookie 铸造失败: %s", platform, exc)
        finally:
            self._minting[platform] = False

        if not cookie:
            return

        if not self._loaded:
            self._load()
        self._snapshot[platform] = {"cookie": cookie, "ts": int(time.time())}
        self._fail[platform] = 0
        try:
            _store_path().write_text(
                json.dumps(self._snapshot, ensure_ascii=False), encoding="utf-8"
            )
        except Exception:  # noqa: BLE001
            pass
        log.info("%s cookie 铸造成功（%d 项）", platform, cookie.count(";") + 1)


_pool: CookiePool | None = None


def get_pool() -> CookiePool:
    global _pool
    if _pool is None:
        _pool = CookiePool()
    return _pool
