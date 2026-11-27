"""链接归一化：从一坨带 emoji 的分享文案里揪出真实 URL，并识别平台。"""
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from ..config import UA_MOBILE
from .errors import BizError
from .http import get_client

# 中文标点不参与 URL，否则会把「看看这个 https://xxx 好有意思」整句吞进去
URL_RE = re.compile(r"https?://[^\s\u4e00-\u9fff，。！？、；：“”‘’（）【】《》]+")

# 域名 -> 平台（子域匹配）
DOMAIN_MAP: dict[str, str] = {
    "douyin.com": "douyin",
    "iesdouyin.com": "douyin",
    "xiaohongshu.com": "xhs",
    "xhslink.com": "xhs",
    "xhslink.cn": "xhs",
    "channels.weixin.qq.com": "channels",
    "finder.video.qq.com": "channels",
}

SHORT_DOMAINS = ("v.douyin.com", "xhslink.com", "xhslink.cn")

# 抖音/小红书 URL 里的内容 ID
DOUYIN_ID_RE = re.compile(r"/(?:video|note|share/video|share/note)/(\d{15,25})")
XHS_ID_RE = re.compile(r"/(?:explore|discovery/item|item)/([0-9a-fA-F]{16,32})")
XHS_TOKEN_RE = re.compile(r"[?&]xsec_token=([^&#]+)")


@dataclass
class LinkInfo:
    platform: str
    url: str
    content_id: str = ""
    xsec_token: str = ""


def _host(url: str) -> str:
    return (urlparse(url).netloc or "").lower()


def detect_platform(url: str) -> str:
    host = _host(url)
    if "/sph/" in url and "weixin.qq.com" in host:
        return "channels"
    for domain, platform in DOMAIN_MAP.items():
        if host == domain or host.endswith("." + domain):
            return platform
    raise BizError(1002)


def is_short(url: str) -> bool:
    host = _host(url)
    return any(host == d or host.endswith("." + d) for d in SHORT_DOMAINS)


def extract_ids(platform: str, url: str) -> tuple[str, str]:
    """返回 (content_id, xsec_token)。"""
    if platform == "douyin":
        m = DOUYIN_ID_RE.search(url)
        if not m:
            # 短链跳转后可能是 ?modal_id=xxx 的形式
            m2 = re.search(r"[?&]modal_id=(\d{15,25})", url)
            if m2:
                return m2.group(1), ""
            raise BizError(1001, "抖音链接里没找到作品 ID")
        return m.group(1), ""
    if platform == "xhs":
        m = XHS_ID_RE.search(url)
        if not m:
            raise BizError(1001, "小红书链接里没找到笔记 ID")
        t = XHS_TOKEN_RE.search(url)
        return m.group(1), (t.group(1) if t else "")
    if platform == "channels":
        # 分享链接形如 https://weixin.qq.com/sph/AFWYoXF5Bw
        m = re.search(r"/sph/([A-Za-z0-9_-]+)", url)
        return (m.group(1) if m else ""), ""
    raise BizError(1002)


async def _follow(url: str) -> str:
    """短链跟随跳转。用 GET + stream，只要 header 不要 body。"""
    client = get_client()
    try:
        async with client.stream("GET", url, headers={"User-Agent": UA_MOBILE}) as r:
            final = str(r.url)
            if not is_short(final):
                return final
            # 少数情况返回 200 + JS 跳转，从 HTML 里兜底找目标地址
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > 200_000:
                    break
            text = body.decode("utf-8", "ignore")
            for pattern in (
                r"https?://www\.xiaohongshu\.com/[^\s\"'<>\\]+",
                r"https?://www\.iesdouyin\.com/[^\s\"'<>\\]+",
                r"https?://www\.douyin\.com/[^\s\"'<>\\]+",
            ):
                if m := re.search(pattern, text):
                    return m.group(0).replace("&amp;", "&")
            return final
    except Exception as exc:  # noqa: BLE001
        raise BizError(1001, f"短链跳转失败：{exc}") from exc


async def normalize(text: str) -> LinkInfo:
    """入口：任意用户输入 -> 平台 + 可解析的完整 URL + 内容 ID。"""
    if not text or not text.strip():
        raise BizError(1001)

    candidates = URL_RE.findall(text.strip())
    if not candidates:
        raise BizError(1001, "没有找到链接，请粘贴完整分享文案")

    last_error: BizError | None = None
    for raw in candidates:
        url = raw.rstrip("，。、）；】》!！?？")
        try:
            platform = detect_platform(url)
        except BizError as exc:
            last_error = exc
            continue

        if is_short(url):
            url = await _follow(url)

        content_id, token = extract_ids(platform, url)
        return LinkInfo(platform=platform, url=url, content_id=content_id, xsec_token=token)

    raise last_error or BizError(1001)
