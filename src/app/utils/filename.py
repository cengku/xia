"""文件名处理：净化非法字符、推断扩展名、避免重名。"""
import re
from urllib.parse import urlparse

INVALID_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')
MULTI_SPACE = re.compile(r"\s+")

EXT_BY_TYPE = {"video": "mp4", "image": "jpg", "audio": "mp3"}


def safe_filename(name: str, fallback: str = "media", max_len: int = 80) -> str:
    name = INVALID_CHARS.sub("_", (name or "").strip())
    name = MULTI_SPACE.sub(" ", name).strip(" .")
    if not name:
        name = fallback
    if len(name) > max_len:
        name = name[:max_len].rstrip(" .")
    return name


def guess_ext(url: str, media_type: str = "video") -> str:
    path = urlparse(url).path.lower()
    for ext in ("mp4", "m4a", "mp3", "jpg", "jpeg", "png", "webp", "heic", "gif"):
        if path.endswith("." + ext):
            return "jpg" if ext == "jpeg" else ext
    return EXT_BY_TYPE.get(media_type, "bin")


def build_filename(prefix: str, index: int, total: int, ext: str, suffix: str = "") -> str:
    """total>1 时按 01/02 编号，保证顺序不乱。"""
    stem = safe_filename(prefix or "media")
    if suffix:
        stem = f"{stem}_{safe_filename(suffix, max_len=40)}"
    if total > 1:
        return f"{stem}_{index + 1:02d}.{ext}"
    return f"{stem}.{ext}"
