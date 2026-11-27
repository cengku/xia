"""浏览器启动工具：优先复用系统已装的 Chrome / Edge，避免下载 Chromium。

很多内网环境下 playwright install chromium 会卡住，而 Windows/macOS 通常已有浏览器。
"""
import logging

log = logging.getLogger("browser")

CHANNELS = ("chrome", "msedge")
ARGS = [
    "--no-sandbox",
    "--disable-blink-features=AutomationControlled",
    "--disable-dev-shm-usage",
]


async def launch_browser(playwright):
    for channel in CHANNELS:
        try:
            browser = await playwright.chromium.launch(
                channel=channel, headless=True, args=ARGS
            )
            log.info("使用系统浏览器 channel=%s", channel)
            return browser
        except Exception:  # noqa: BLE001
            continue
    log.info("回退到 playwright 自带 chromium")
    return await playwright.chromium.launch(headless=True, args=ARGS)


async def new_context(browser, user_agent: str):
    context = await browser.new_context(
        user_agent=user_agent,
        viewport={"width": 1440, "height": 900},
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
    )
    # 抹掉最明显的自动化特征
    await context.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
    )
    return context
