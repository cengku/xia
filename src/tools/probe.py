"""链路探测：用真实浏览器打开平台首页，抓一个当前可用的作品 ID，再跑一遍解析。

用途：在没有现成链接时验证「cookie 能否铸造 + 解析链路是否通」。

    python tools/probe.py douyin
    python tools/probe.py xhs
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import UA_DESKTOP, get_settings  # noqa: E402
from app.core.cookie_pool import get_pool  # noqa: E402
from app.models import db  # noqa: E402

HOME = {"douyin": "https://www.douyin.com/", "xhs": "https://www.xiaohongshu.com/explore"}
# 抖音首页实际走的是 v2 module/feed（不是 v1 tab/feed），详情在 www-hj 域名下
FEED_PATHS = {
    "douyin": ("/aweme/v2/web/module/feed/", "aweme_list", "aweme_id"),
    "xhs": ("/api/sns/web/v1/homefeed", "items", "id"),
}


async def probe(platform: str) -> list[str]:
    from playwright.async_api import async_playwright

    found: list[str] = []
    feed_path, list_key, id_key = FEED_PATHS[platform]

    async with async_playwright() as p:
        from app.utils.browser import launch_browser, new_context

        browser = await launch_browser(p)
        context = await new_context(browser, UA_DESKTOP)
        page = await context.new_page()

        async def on_response(resp):
            if feed_path not in resp.url:
                return
            try:
                data = await resp.json()
            except Exception:  # noqa: BLE001
                return
            for item in data.get(list_key) or []:
                value = item.get(id_key) or (item.get("note_card") or {}).get(id_key)
                if value:
                    found.append(str(value))

        page.on("response", on_response)
        print(f"打开 {HOME[platform]} …")
        await page.goto(HOME[platform], wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(9000)

        cookies = await context.cookies()
        cookie_str = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        await browser.close()

    pool = get_pool()
    if cookie_str:
        pool._snapshot[platform] = {"cookie": cookie_str, "ts": __import__("time").time()}
        pool._loaded = True
        print(f"已获得 cookie：{cookie_str.count(';') + 1} 项")

    print(f"捕获作品 ID：{found[:5] or '无'}")
    return found


async def verify(platform: str, content_id: str) -> None:
    from app.adapters.registry import get_adapter
    from app.core.linker import LinkInfo

    adapter = get_adapter(platform)
    if platform == "douyin":
        link = LinkInfo(platform="douyin", url=f"https://www.douyin.com/video/{content_id}", content_id=content_id)
    else:
        link = LinkInfo(platform="xhs", url="", content_id=content_id)

    try:
        result = await adapter.parse(link)
    except Exception as exc:  # noqa: BLE001
        print(f"解析失败：{exc}")
        return

    print(f"\n解析成功：{result.title[:40] or '(无标题)'}")
    print(f"  作者 {result.author_name}  类型 {result.content_type}  媒体 {len(result.medias)} 个")
    for media in result.medias[:5]:
        print(f"  - {media.type:5} {media.quality or '-':8} {media.url[:90]}")


async def main() -> None:
    platform = sys.argv[1] if len(sys.argv) > 1 else "douyin"
    db.init_db()
    ids = await probe(platform)
    if ids:
        await verify(platform, ids[0])
    else:
        print("没有抓到作品 ID，可能是未登录或页面结构变化。可改为手动配置 cookie 后重试。")


if __name__ == "__main__":
    asyncio.run(main())
