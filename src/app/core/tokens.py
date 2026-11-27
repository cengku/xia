"""下载令牌：把上游 CDN 地址包成带签名、带过期时间的代理地址。

前端拿到的是 /api/dl/<token>，无法拿到也无法篡改真实 URL，
避免服务被当成免费代理刷流量（方案 §7.4 防滥用）。
"""
import base64
import hashlib
import hmac
import json
import time

from ..config import get_settings


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign(body: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, body.encode(), hashlib.sha256).hexdigest()[:16]


def sign_url(
    url: str, referer: str, filename: str, ttl: int | None = None, inline: bool = False
) -> str:
    s = get_settings()
    payload = {
        "u": url,
        "r": referer,
        "f": filename,
        "e": int(time.time()) + (ttl or s.token_ttl),
        "i": 1 if inline else 0,
    }
    body = _b64e(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
    return f"{body}.{_sign(body)}"


def verify_token(token: str) -> dict:
    """校验失败或过期都抛 ValueError，由调用方转成 2001。"""
    try:
        body, sig = token.rsplit(".", 1)
    except ValueError:
        raise ValueError("malformed token")
    if not hmac.compare_digest(sig, _sign(body)):
        raise ValueError("bad signature")
    payload = json.loads(_b64d(body))
    if payload.get("e", 0) < time.time():
        raise ValueError("expired")
    return payload
