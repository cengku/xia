"""解析编排：链接归一化 -> 缓存 -> 适配器 -> 令牌化输出。

对外响应里的所有上游 URL 都被替换成本地代理地址，
前端既拿不到真实地址（防滥用），也不会因防盗链 403。
"""
import time

from .adapters.registry import get_adapter
from .core.linker import normalize
from .core.tokens import sign_url
from .models import db
from .models.schema import MediaPublic, ParseResponse, ParseResult
from .utils.filename import guess_ext, safe_filename
from .utils.text import strip_tags


def _file_prefix(result: ParseResult, max_len: int = 40) -> str:
    """标题里常带 #话题 @作者，做文件名会很脏，先剥掉。"""
    title = strip_tags(result.title)
    return safe_filename(title or f"{result.platform}_{result.content_id}", "media", max_len)


def _filenames(result: ParseResult) -> list[str]:
    prefix = _file_prefix(result)
    images = [m for m in result.medias if m.type == "image"]
    videos = [m for m in result.medias if m.type == "video" and not m.is_live_photo]

    names: list[str] = []
    image_no = 0
    live_no = 0
    for media in result.medias:
        ext = media.ext or guess_ext(media.url, media.type)
        if media.type == "audio":
            names.append(f"{prefix}_bgm.{ext}")
        elif media.type == "video" and media.is_live_photo:
            live_no += 1
            names.append(f"{prefix}_live_{live_no:02d}.{ext}")
        elif media.type == "video":
            if media.quality == "slideshow":
                names.append(f"{prefix}_slideshow.{ext}")
            elif len(videos) > 1 and media.quality:
                names.append(f"{prefix}_{media.quality}.{ext}")
            else:
                names.append(f"{prefix}.{ext}")
        else:
            image_no += 1
            if len(images) > 1:
                names.append(f"{prefix}_{image_no:02d}.{ext}")
            else:
                names.append(f"{prefix}.{ext}")

    # 同名去重
    seen: dict[str, int] = {}
    out: list[str] = []
    for name in names:
        if name in seen:
            seen[name] += 1
            stem, dot, ext = name.rpartition(".")
            out.append(f"{stem}_{seen[name]}.{ext}" if dot else f"{name}_{seen[name]}")
        else:
            seen[name] = 1
            out.append(name)
    return out


def _inline(url: str | None, referer: str) -> str | None:
    if not url:
        return None
    return f"/api/dl/{sign_url(url, referer, 'inline', inline=True)}"


def to_public(
    result: ParseResult, referer: str, task_id: str, from_cache: bool = False
) -> ParseResponse:
    names = _filenames(result)
    medias: list[MediaPublic] = []
    for media, name in zip(result.medias, names):
        token = sign_url(media.url, referer, name)
        medias.append(
            MediaPublic(
                type=media.type,
                url=f"/api/dl/{token}",
                ext=media.ext,
                quality=media.quality,
                width=media.width,
                height=media.height,
                size=media.size,
                cover=_inline(media.cover, referer),
                is_live_photo=media.is_live_photo,
                index=media.index,
                filename=name,
            )
        )

    return ParseResponse(
        task_id=task_id,
        platform=result.platform,
        content_id=result.content_id,
        content_type=result.content_type,
        title=result.title,
        desc=result.desc,
        author_name=result.author_name,
        author_id=result.author_id,
        author_avatar=_inline(result.author_avatar, referer),
        cover=_inline(result.cover, referer),
        duration_ms=result.duration_ms,
        stats=result.stats,
        medias=medias,
        parsed_at=result.parsed_at or int(time.time()),
        from_cache=from_cache,
    )


async def parse_text(text: str, force_refresh: bool = False) -> ParseResponse:
    link = await normalize(text)
    adapter = get_adapter(link.platform)

    if not force_refresh:
        cached = db.get_cached(link.platform, link.content_id)
        if cached:
            task = db.get_task_by_content(link.platform, link.content_id)
            return to_public(cached, adapter.referer, task or "", from_cache=True)

    result = await adapter.parse(link)
    task_id = db.save_success(link.platform, link.content_id, link.url, result)
    return to_public(result, adapter.referer, task_id, from_cache=False)
