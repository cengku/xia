"""找一个当前可访问的抖音图文作品，用来验证 aweme_type=68 分支。

    python tools/find_note.py
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import UA_DESKTOP  # noqa: E402
from app.models import db  # noqa: E402

FEED_PATH = "/aweme/v2/web/module/feed/"


async def main() -> None:
    from playwright.async_api import async_playwright

    from app.utils.browser import launch_browser, new_context

    candidates: list[dict] = []

    async with async_playwright() as p:
        browser = await launch_browser(p)
        context = await new_context(browser, UA_DESKTOP)
        page = await context.new_page()

        async def on_response(resp):
            if FEED_PATH not in resp.url:
                return
            try:
                data = await resp.json()
            except Exception:  # noqa: BLE001
                return
            for item in data.get("aweme_list") or []:
                aweme_id = item.get("aweme_id")
                if not aweme_id:
                    continue
                if any(c["id"] == aweme_id for c in candidates):
                    continue
                images = item.get("images") or []
                candidates.append(
                    {
                        "id": aweme_id,
                        "type": item.get("aweme_type"),
                        "images": len(images),
                        "desc": (item.get("desc") or "")[:30],
                        "has_video": bool((item.get("video") or {}).get("play_addr")),
                    }
                )

        page.on("response", on_response)
        print("打开抖音首页，滚动收集图文作品 …")
        await page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(6000)
        for i in range(6):
            await page.mouse.wheel(0, 2400)
            await page.wait_for_timeout(2500)
        await browser.close()

    notes = [c for c in candidates if c["images"] > 0]
    print(f"共收集 {len(candidates)} 条，其中带 images 的 {len(notes)} 条\n")
    for c in candidates[:40]:
        flag = "图文" if c["images"] else "视频"
        print(f"  {c['id']}  type={c['type']:<3} images={c['images']} {flag}  {c['desc']}")

    if notes:
        Path("data/tmp").mkdir(parents=True, exist_ok=True)
        Path("data/tmp/notes.json").write_text(
            json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(f"\n已保存候选：data/tmp/notes.json（{len(notes)} 条）")
        print(f"验证命令：python tools/probe.py douyin {notes[0]['id']}")


if __name__ == "__main__":
    db.init_db()
    asyncio.run(main())
