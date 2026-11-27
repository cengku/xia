"""抖音适配器。

双通道设计（方案 §7.2）：
  A. iteminfo 接口 —— 纯 JSON，最快，无需签名
  B. 分享页 _ROUTER_DATA —— HTML 内嵌数据，覆盖部分 A 失效的作品

两者都拿不到时才报错。a_bogus 签名通道作为后续增强（见 signer/douyin_abogus.py）。

关键点：上游给的 play_addr 常是 /playwm/（水印流），把路径段换成 /play/ 即原始流。
"""
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from ..config import UA_MOBILE, get_settings
from ..core.cookie_pool import get_pool
from ..core.errors import BizError
from ..core.http import gate, get_client
from ..core.linker import LinkInfo
from ..models.schema import Media, ParseResult
from ..utils.filename import guess_ext
from ..utils.jsjson import extract_js_object, find_first, walk
from ..utils.text import clean_title
from .base import BaseAdapter

WEB_DETAIL_API = "https://www.douyin.com/aweme/v1/web/aweme/detail/"
ITEMINFO_API = "https://www.iesdouyin.com/web/api/v2/aweme/iteminfo/"
SHARE_PAGES = (
    "https://www.iesdouyin.com/share/video/{}/",
    "https://www.iesdouyin.com/share/note/{}/",
)

# 这些参数会让 CDN 返回带角标/水印的流
DROP_PARAMS = {"logo_name", "logo_type", "watermark", "watermark_type"}


def _extract_mstoken(cookie: str) -> str:
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("msToken="):
            return part[8:]
    return ""


def _clean_url(url: str) -> str:
    """水印流 -> 原始流，并去掉角标相关参数。"""
    if not url:
        return ""
    url = url.replace("http://", "https://", 1)
    if "/playwm/" in url:
        url = url.replace("/playwm/", "/play/")
    parts = urlparse(url)
    if not parts.query:
        return url
    pairs = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k not in DROP_PARAMS
    ]
    return urlunparse(parts._replace(query=urlencode(pairs)))


def _pick_url(node: dict | None, prefer_uri: bool = False) -> str:
    if not isinstance(node, dict):
        return ""
    uri = node.get("uri") or ""
    # 图文作品的 uri 直接就是 CDN 完整地址（不是 v0300 这种视频 ID），
    # 拿它去拼 play/?video_id= 会得到一个空响应
    if isinstance(uri, str) and uri.startswith("http"):
        return _clean_url(uri)
    # 视频优先用 uri 重拼：url_list 里给的常是 playwm + logo_name 的水印流
    if prefer_uri and isinstance(uri, str) and uri.startswith("v"):
        return f"https://aweme.snssdk.com/aweme/v1/play/?video_id={uri}&ratio=1080p&line=0"
    for url in node.get("url_list") or []:
        if isinstance(url, str) and url.startswith("http"):
            return _clean_url(url)
    if isinstance(uri, str) and uri.startswith("v"):
        return f"https://aweme.snssdk.com/aweme/v1/play/?video_id={uri}&ratio=1080p&line=0"
    return ""


class DouyinAdapter(BaseAdapter):
    platform = "douyin"
    display_name = "抖音"
    referer = "https://www.douyin.com/"

    def _headers(self, referer: str = "https://www.iesdouyin.com/") -> dict:
        headers = {
            "User-Agent": UA_MOBILE,
            "Referer": referer,
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        cookie = get_settings().douyin_cookie or get_pool().nowait("douyin")
        if cookie:
            headers["Cookie"] = cookie
        return headers

    async def parse(self, link: LinkInfo) -> ParseResult:
        async with gate(self.platform):
            item = await self._fetch_item(link.content_id)
        return self._build(item)

    async def _fetch_item(self, aweme_id: str) -> dict:
        # 通道 A：分享页内嵌 _ROUTER_DATA。实测最稳，且不需要 cookie 与签名
        if item := await self._fetch_from_share(aweme_id):
            return item
        # 通道 B：web detail + a_bogus。需要完整登录态（UIFID），有则成功率更高
        if item := await self._fetch_from_web(aweme_id):
            return item
        # 通道 C：老版 iteminfo（多数已废弃，仅兜底）
        if item := await self._fetch_from_iteminfo(aweme_id):
            return item

        raise BizError(1003, "抖音未返回作品数据，可能已删除、私密或需要登录")

    async def _fetch_from_web(self, aweme_id: str) -> dict | None:
        from ..core.signer.douyin_abogus import (
            AVAILABLE,
            DEFAULT_UA,
            random_mstoken,
            sign_query,
        )

        if not AVAILABLE:
            return None

        cookie = get_settings().douyin_cookie
        params = {
            "device_platform": "webapp",
            "aid": "6383",
            "channel": "channel_pc_web",
            "aweme_id": aweme_id,
            "pc_client_type": "1",
            "version_code": "170400",
            "version_name": "17.4.0",
            "cookie_enabled": "true",
            "screen_width": "1920",
            "screen_height": "1080",
            "browser_language": "zh-CN",
            "browser_platform": "Win32",
            "browser_name": "Chrome",
            "browser_version": "131.0.0.0",
            "browser_online": "true",
            "engine_name": "Blink",
            "engine_version": "131.0.0.0",
            "os_name": "Windows",
            "os_version": "10",
            "cpu_core_num": "8",
            "device_memory": "8",
            "platform": "PC",
            "downlink": "10",
            "effective_type": "4g",
            "round_trip_time": "50",
            "msToken": _extract_mstoken(cookie) or random_mstoken(),
        }
        try:
            signed = sign_query(urlencode(params), DEFAULT_UA)
            headers = self._headers(referer="https://www.douyin.com/")
            headers["User-Agent"] = DEFAULT_UA
            resp = await get_client().get(f"{WEB_DETAIL_API}?{signed}", headers=headers)
            if resp.status_code != 200:
                return None
            detail = (resp.json() or {}).get("aweme_detail")
            if isinstance(detail, dict) and detail.get("aweme_id"):
                return detail
        except Exception:  # noqa: BLE001
            return None
        return None

    async def _fetch_from_share(self, aweme_id: str) -> dict | None:
        for tpl in SHARE_PAGES:
            try:
                resp = await get_client().get(
                    tpl.format(aweme_id), headers=self._headers()
                )
                if resp.status_code != 200:
                    continue
                data = extract_js_object(resp.text, "_ROUTER_DATA")
                found = find_first(
                    data,
                    lambda node: isinstance(node.get("item_list"), list)
                    and node["item_list"]
                    and isinstance(node["item_list"][0], dict),
                )
                if found:
                    return found["item_list"][0]
            except Exception:  # noqa: BLE001
                continue
        return None

    async def _fetch_from_iteminfo(self, aweme_id: str) -> dict | None:
        try:
            resp = await get_client().get(
                ITEMINFO_API, params={"item_ids": aweme_id}, headers=self._headers()
            )
            if resp.status_code != 200:
                return None
            items = (resp.json() or {}).get("item_list") or []
            if items and isinstance(items[0], dict):
                return items[0]
        except Exception:  # noqa: BLE001
            return None
        return None

    def _build(self, item: dict) -> ParseResult:
        aweme_id = str(item.get("aweme_id") or "")
        if not aweme_id:
            raise BizError(1003)

        video = item.get("video") or {}
        images = item.get("images") or []
        author = item.get("author") or {}
        music = item.get("music") or {}
        stats = item.get("statistics") or {}

        medias: list[Media] = []
        seen: set[str] = set()

        def add(media: Media) -> None:
            if not media.url or media.url in seen:
                return
            seen.add(media.url)
            media.index = len(medias)
            medias.append(media)

        cover = _pick_url(video.get("cover") or video.get("origin_cover") or {})

        # 有 images 就是图文作品（aweme_type 2 老图集 / 68 新图文）。
        # 这类作品仍带一个 video 字段，但那是平台把图片合成的轮播视频，只取一档。
        is_note = bool(images)

        if is_note:
            play = video.get("play_addr") or {}
            url = _pick_url(play, prefer_uri=True)
            if url:
                add(
                    Media(
                        type="video",
                        url=url,
                        ext="mp4",
                        quality="slideshow",
                        width=play.get("width") or video.get("width"),
                        height=play.get("height") or video.get("height"),
                        size=play.get("data_size") or video.get("data_size"),
                        cover=cover,
                    )
                )
        else:
            # 视频：bit_rate 里有多档清晰度，按高度降序
            rates = [r for r in (video.get("bit_rate") or []) if isinstance(r, dict)]
            rates.sort(
                key=lambda r: ((r.get("play_addr") or {}).get("height") or 0), reverse=True
            )
            for rate in rates:
                play = rate.get("play_addr") or {}
                url = _pick_url(play, prefer_uri=True)
                if url:
                    add(
                        Media(
                            type="video",
                            url=url,
                            ext="mp4",
                            quality=_quality_label(play.get("height"), rate.get("gear_name")),
                            width=play.get("width"),
                            height=play.get("height"),
                            size=play.get("data_size"),
                            cover=cover,
                        )
                    )

            if not any(m.type == "video" for m in medias):
                play = video.get("play_addr") or {}
                url = _pick_url(play, prefer_uri=True)
                if url:
                    add(
                        Media(
                            type="video",
                            url=url,
                            ext="mp4",
                            quality=_quality_label(
                                play.get("height") or video.get("height"), None, "1080p"
                            ),
                            width=play.get("width") or video.get("width"),
                            height=play.get("height") or video.get("height"),
                            size=play.get("data_size") or video.get("data_size"),
                            cover=cover,
                        )
                    )

        # 图集 + 实况图
        for img in images:
            if not isinstance(img, dict):
                continue
            url = _pick_url(img)
            if url:
                add(
                    Media(
                        type="image",
                        url=url,
                        ext=guess_ext(url, "image"),
                        quality="origin",
                        width=img.get("width"),
                        height=img.get("height"),
                        cover=url,
                    )
                )
            live = (img.get("video") or {}).get("play_addr") or {}
            live_url = _pick_url(live, prefer_uri=True)
            if live_url:
                add(
                    Media(
                        type="video",
                        url=live_url,
                        ext="mp4",
                        quality="live",
                        width=live.get("width"),
                        height=live.get("height"),
                        cover=url,
                        is_live_photo=True,
                    )
                )

        # BGM
        bgm = _pick_url(music.get("play_url") or {})
        if bgm:
            add(Media(type="audio", url=bgm, ext=guess_ext(bgm, "audio"), quality="bgm"))

        if not medias:
            raise BizError(1003, "该作品没有可下载的媒体资源")

        content_type = "image" if is_note else "video"

        desc = (item.get("desc") or "").strip()
        title = clean_title(desc.split("\n")[0]) or f"抖音作品 {aweme_id}"

        return ParseResult(
            platform=self.platform,
            content_id=aweme_id,
            content_type=content_type,
            title=title,
            desc=desc,
            author_name=(author.get("nickname") or "").strip(),
            author_id=str(author.get("sec_uid") or author.get("uid") or ""),
            author_avatar=_pick_url(author.get("avatar_thumb") or {}),
            cover=cover,
            duration_ms=video.get("duration") or item.get("duration"),
            stats={
                "digg": stats.get("digg_count", 0),
                "comment": stats.get("comment_count", 0),
                "share": stats.get("share_count", 0),
                "collect": stats.get("collect_count", 0),
            },
            medias=medias,
            parsed_at=int(time.time()),
        )


def _quality_label(height: int | None, gear: str | None, fallback: str = "origin") -> str:
    if height:
        if height >= 1080:
            return "1080p"
        if height >= 720:
            return "720p"
        return f"{height}p"
    return gear or fallback
