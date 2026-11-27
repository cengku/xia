"""前端联调截图：填入链接、点击解析、等结果渲染，输出截图。

    python tools/shot.py "https://www.douyin.com/video/xxx"
    python tools/shot.py --multi      # 用多条链接验证批量模式
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import UA_DESKTOP  # noqa: E402
from app.utils.browser import launch_browser, new_context  # noqa: E402

ARG = sys.argv[1] if len(sys.argv) > 1 else ""

MULTI = "\n".join(
    [
        "7.43 复制打开抖音，看看【某人】的作品 https://www.douyin.com/video/7704054229661479011 真好看",
        "https://www.douyin.com/note/7450744229229235491",
        "https://www.xiaohongshu.com/discovery/item/6ac6de69000000000a026005"
        "?xsec_token=<your_xsec_token>&xsec_source=pc_share",
        "这段文字里没有链接",
    ]
)

URL = MULTI if ARG in ("--multi", "") else ARG
OUT = Path(__file__).resolve().parent.parent / "data" / "tmp" / "ui.png"


async def main() -> None:
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await launch_browser(p)
        context = await new_context(browser, UA_DESKTOP)
        page = await context.new_page()

        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        await page.goto("http://127.0.0.1:8000/", wait_until="networkidle", timeout=30000)
        await page.fill("#url", URL)
        await page.click("#go")
        print("已提交解析，等待结果…")

        try:
            await page.wait_for_selector(".task", timeout=180000)
        except Exception:  # noqa: BLE001
            msg = await page.inner_text("#msg")
            print(f"解析未成功，页面提示：{msg}")
            await page.screenshot(path=str(OUT), full_page=True)
            await browser.close()
            return

        await page.wait_for_timeout(5000)
        cards = await page.locator(".item").count()
        tasks = await page.locator(".task").count()
        fails = await page.locator(".fail").count()
        count = await page.inner_text("#count")
        print(f"结果：{tasks} 个作品、{cards} 个媒体、{fails} 条失败，底栏「{count}」")
        if errors:
            print("控制台错误：", errors[:3])

        OUT.parent.mkdir(parents=True, exist_ok=True)
        await page.screenshot(path=str(OUT), full_page=True)
        print(f"截图已保存 {OUT}")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
