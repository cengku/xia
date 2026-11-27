"""统一资源模型。所有平台适配器的输出都收敛到这里。"""
from typing import Literal, Optional

from pydantic import BaseModel, Field

Platform = Literal["douyin", "xhs", "channels"]
MediaType = Literal["video", "image", "audio"]


class Media(BaseModel):
    type: MediaType
    url: str                                   # 上游 CDN 原始地址（无水印），绝不直接下发前端
    ext: str = "mp4"
    quality: Optional[str] = None              # 1080p / 720p / origin
    width: Optional[int] = None
    height: Optional[int] = None
    size: Optional[int] = None
    cover: Optional[str] = None
    is_live_photo: bool = False
    index: int = 0


class ParseResult(BaseModel):
    platform: Platform
    content_id: str
    content_type: Literal["video", "image", "mixed"]
    title: str = ""
    desc: str = ""
    author_name: str = ""
    author_id: str = ""
    author_avatar: Optional[str] = None
    cover: Optional[str] = None
    duration_ms: Optional[int] = None
    stats: dict = Field(default_factory=dict)
    medias: list[Media] = Field(default_factory=list)
    parsed_at: int = 0
    from_cache: bool = False
    raw: Optional[dict] = None


class MediaPublic(BaseModel):
    """下发给前端的媒体条目：url 已被替换为带签名的代理地址。"""
    type: MediaType
    url: str
    ext: str
    quality: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    size: Optional[int] = None
    cover: Optional[str] = None
    is_live_photo: bool = False
    index: int = 0
    filename: str = ""


class ParseResponse(BaseModel):
    task_id: str
    platform: Platform
    content_id: str
    content_type: Literal["video", "image", "mixed"]
    title: str
    desc: str
    author_name: str
    author_id: str
    author_avatar: Optional[str] = None
    cover: Optional[str] = None
    duration_ms: Optional[int] = None
    stats: dict = Field(default_factory=dict)
    medias: list[MediaPublic] = Field(default_factory=list)
    parsed_at: int = 0
    from_cache: bool = False
