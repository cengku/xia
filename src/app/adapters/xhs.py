"""小红书适配器。

主通道：笔记页 __INITIAL_STATE__（无需签名，只需 a1 类游客 cookie）
备通道：edith /api/sns/web/v1/feed + xhshow 纯算签名（需 web_session）

原图获取要点：CDN 地址形如 .../xxx!nd_dft_wlteh_webp_3，
`!` 之后是转码指令，截断即原图；infoList 里 imageScene == WB_DFT 的更可靠。
"""
import time

from ..config import UA_DESKTOP, get_settings
from ..core.cookie_pool import get_pool
from ..core.errors import BizError
from ..core.http import gate, get_client
from ..core.linker import LinkInfo
from ..models.schema import Media, ParseResult
from ..utils.filename import guess_ext
from ..utils.jsjson import extract_js_object, find_first
from ..utils.text import clean_title
from .base import BaseAdapter

NOTE_PAGE = "https://www.xiaohongshu.com/explore/{note_id}"
IMAGE_CDN = "https://sns-img-qc.xhscdn.com/{file_id}"
LIVE_CODECS = ("EF4", "EF5", "EF6", "EF7")


def _absolute(url: str) -> str:
    return url.replace("http://", "https://", 1) if url else ""


def _origin_image_url(image: dict) -> str:
    """原图地址：用 fileId 拼图片 CDN。

    平台给的 urlDefault 带 `!nd_dft_wlteh_jpg_3` 转码后缀，只能拿到 1080 宽的
    压缩图；而把后缀去掉会 403。真正的原图在 sns-img-qc / sns-img-bd 上，
    路径就是 fileId（形如 notes_uhdr/1040g3qo...），实测 3.3MB / 4032x3024。
    """
    file_id = (image.get("fileId") or "").strip()
    if file_id:
        return IMAGE_CDN.format(file_id=file_id)
    return _preview_image_url(image)


def _preview_image_url(image: dict) -> str:
    """预览图：带转码后缀的那个，体积小，拿来当封面。"""
    for key in ("urlDefault", "urlPre", "url"):
        url = _absolute(image.get(key) or "")
        if url:
            return url
    for info in image.get("infoList") or []:
        if isinstance(info, dict) and info.get("url"):
            return _absolute(info["url"])
    return ""


def _live_photo_url(image: dict) -> str:
    """实况图附带的短视频。"""
    if not image.get("livePhoto"):
        return ""
    stream = image.get("stream") or {}
    for codec in LIVE_CODECS:
        for item in stream.get(codec) or []:
            url = _absolute((item or {}).get("masterUrl") or "")
            if url:
                return url
    return ""


class XHSAdapter(BaseAdapter):
    platform = "xhs"
    display_name = "小红书"
    referer = "https://www.xiaohongshu.com/"

    def _headers(self) -> dict:
        headers = {
            "User-Agent": UA_DESKTOP,
            "Referer": "https://www.xiaohongshu.com/",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        cookie = get_settings().xhs_cookie or get_pool().nowait("xhs")
        if cookie:
            headers["Cookie"] = cookie
        return headers

    async def parse(self, link: LinkInfo) -> ParseResult:
        async with gate(self.platform):
            note = await self._fetch_from_page(link)
            if note is None:
                note = await self._fetch_from_api(link)
        if not note:
            raise BizError(1003, "小红书未返回笔记数据，可能已删除或链接缺少 xsec_token")
        return self._build(note, link.content_id)

    async def _fetch_from_page(self, link: LinkInfo) -> dict | None:
        params = {}
        if link.xsec_token:
            params = {"xsec_token": link.xsec_token, "xsec_source": "pc_share"}
        try:
            resp = await get_client().get(
                NOTE_PAGE.format(note_id=link.content_id),
                params=params,
                headers=self._headers(),
            )
            if resp.status_code != 200:
                return None
            state = extract_js_object(resp.text, "__INITIAL_STATE__")
            if not state:
                return None
            detail = state.get("note", {}).get("noteDetailMap") or {}
            if link.content_id in detail:
                return detail[link.content_id].get("note")
            # key 可能是 "undefined" 或首次加载的任意 key
            for value in detail.values():
                note = (value or {}).get("note")
                if isinstance(note, dict) and note.get("noteId"):
                    return note
            return find_first(state, lambda n: bool(n.get("imageList") or n.get("video")))
        except BizError:
            raise
        except Exception:  # noqa: BLE001
            return None

    async def _fetch_from_api(self, link: LinkInfo) -> dict | None:
        """需要 xhshow + web_session，环境不具备时直接返回 None。"""
        from ..core.signer.xhs_xs import build_signed_headers

        cookie = get_settings().xhs_cookie
        if not cookie or "a1=" not in cookie:
            return None
        payload = {
            "source_note_id": link.content_id,
            "image_formats": ["jpg", "webp", "avif"],
            "extra": {"need_body_topic": 1},
            "xsec_source": "pc_share",
            "xsec_token": link.xsec_token,
        }
        try:
            headers = build_signed_headers("/api/sns/web/v1/feed", cookie, payload=payload)
        except Exception:  # noqa: BLE001
            return None
        headers.setdefault("User-Agent", UA_DESKTOP)
        headers["Cookie"] = cookie
        headers["Referer"] = f"https://www.xiaohongshu.com/explore/{link.content_id}"
        try:
            resp = await get_client().post(
                "https://edith.xiaohongshu.com/api/sns/web/v1/feed",
                json=payload,
                headers=headers,
            )
            data = resp.json()
            if data.get("code") != 0:
                return None
            items = (data.get("data") or {}).get("items") or []
            if items:
                return items[0].get("note_card")
        except Exception:  # noqa: BLE001
            return None
        return None

    def _build(self, note: dict, note_id: str) -> ParseResult:
        note_id = str(note.get("noteId") or note_id)
        user = note.get("user") or {}
        images = note.get("imageList") or []
        video = note.get("video") or {}

        medias: list[Media] = []
        seen: set[str] = set()

        def add(media: Media) -> None:
            if not media.url or media.url in seen:
                return
            seen.add(media.url)
            media.index = len(medias)
            medias.append(media)

        # 视频：h264/h265/av1 里按高度取最高档
        stream = ((video.get("media") or {}).get("stream")) or {}
        candidates: list[tuple[int, str, int | None, int | None]] = []
        for codec in ("h264", "h265", "av1"):
            for item in stream.get(codec) or []:
                url = (item or {}).get("masterUrl") or ""
                if url:
                    candidates.append(
                        (item.get("height") or 0, url, item.get("width"), item.get("height"))
                    )
        candidates.sort(key=lambda c: c[0], reverse=True)
        cover = _absolute((video.get("image") or {}).get("thumbnail") or "")
        for height, url, width, h in candidates[:3]:
            add(
                Media(
                    type="video",
                    url=url,
                    ext="mp4",
                    quality=f"{height}p" if height else "origin",
                    width=width,
                    height=h,
                    cover=cover or None,
                )
            )

        # 图文原图 + 实况图附带的短视频
        for image in images:
            if not isinstance(image, dict):
                continue
            url = _origin_image_url(image)
            if not url:
                continue
            preview = _preview_image_url(image) or url
            add(
                Media(
                    type="image",
                    url=url,
                    ext=guess_ext(url, "image"),
                    quality="origin",
                    width=image.get("width"),
                    height=image.get("height"),
                    cover=preview,
                )
            )
            live_url = _live_photo_url(image)
            if live_url:
                add(
                    Media(
                        type="video",
                        url=live_url,
                        ext="mp4",
                        quality="live",
                        cover=preview,
                        is_live_photo=True,
                    )
                )

        if not medias:
            raise BizError(1003, "该笔记没有可下载的媒体资源")

        has_video = any(m.type == "video" and not m.is_live_photo for m in medias)
        has_image = any(m.type == "image" for m in medias)
        content_type = "mixed" if (has_video and has_image) else ("image" if has_image else "video")

        desc = (note.get("desc") or "").strip()
        title = (note.get("title") or "").strip() or clean_title(desc.split("\n")[0]) or f"小红书笔记 {note_id}"

        interact = note.get("interactInfo") or {}
        return ParseResult(
            platform=self.platform,
            content_id=note_id,
            content_type=content_type,
            title=title,
            desc=desc,
            author_name=(user.get("nickname") or user.get("nickName") or "").strip(),
            author_id=str(user.get("userId") or user.get("user_id") or ""),
            author_avatar=_absolute(user.get("avatar") or user.get("image") or ""),
            cover=cover or (medias[0].cover if medias else None),
            duration_ms=None,
            stats={
                "digg": interact.get("likedCount", "0"),
                "comment": interact.get("commentCount", "0"),
                "collect": interact.get("collectedCount", "0"),
                "share": interact.get("shareCount", "0"),
            },
            medias=medias,
            parsed_at=int(time.time()),
        )
