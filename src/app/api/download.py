"""流式下载代理。

上游 CDN 全部有防盗链：缺 Referer 直接 403，所以浏览器不能直连。
这里把 token 还原成真实地址，带正确 Referer 转发，并透传 Range 支持断点续传。
"""
import re
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ..config import UA_MOBILE
from ..core.errors import BizError
from ..core.http import get_client
from ..core.tokens import verify_token

router = APIRouter()

PASSTHROUGH = ("content-length", "content-range", "accept-ranges", "last-modified", "etag")


def _content_disposition(filename: str, inline: bool) -> str:
    kind = "inline" if inline else "attachment"
    fallback = re.sub(r"[^\x20-\x7e]", "_", filename) or "file"
    return f"{kind}; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"


@router.get("/dl/{token}")
async def download(token: str, request: Request):
    try:
        payload = verify_token(token)
    except ValueError:
        raise BizError(2001) from None

    url = payload["u"]
    referer = payload.get("r") or ""
    filename = payload.get("f") or "file"

    headers = {
        "User-Agent": UA_MOBILE,
        "Referer": referer,
        "Accept": "*/*",
        "Accept-Encoding": "identity",  # 不解压，保证 Content-Length 与 Range 语义正确
    }
    if rng := request.headers.get("range"):
        headers["Range"] = rng

    client = get_client()
    try:
        upstream = await client.send(
            client.build_request("GET", url, headers=headers), stream=True
        )
    except Exception as exc:  # noqa: BLE001
        raise BizError(2001, f"上游连接失败：{exc}") from exc

    if upstream.status_code >= 400:
        await upstream.aclose()
        if upstream.status_code in (401, 403, 404, 410):
            raise BizError(2001, f"上游拒绝访问（{upstream.status_code}），请重新解析")
        raise BizError(2001, f"上游返回 {upstream.status_code}")

    out = {"Content-Disposition": _content_disposition(filename, bool(payload.get("i")))}
    for key in PASSTHROUGH:
        if value := upstream.headers.get(key):
            out[key.title()] = value
    out.setdefault("Content-Type", upstream.headers.get("content-type", "application/octet-stream"))
    out.setdefault("Cache-Control", "private, max-age=600")

    async def body():
        try:
            async for chunk in upstream.aiter_raw(chunk_size=256 * 1024):
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(body(), status_code=upstream.status_code, headers=out)
