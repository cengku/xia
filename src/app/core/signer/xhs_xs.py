"""小红书 x-s 签名封装。

xhshow 需要从 GitHub 安装（PyPI 上没有）：
    pip install "git+https://github.com/Cloxl/xhshow.git"

实测返回：sign_xs_post / sign_xs_get 直接返回 x-s 字符串（形如 XYS_...），
x-t 需要自行用同一时间戳生成。
未安装时抛 ImportError，由适配器降级到页面解析通道。
"""
import time
from typing import Any

try:
    from xhshow import Xhshow

    _CLIENT: Any = None

    def _client() -> Any:
        global _CLIENT
        if _CLIENT is None:
            _CLIENT = Xhshow()
        return _CLIENT

    AVAILABLE = True
except Exception:  # noqa: BLE001
    AVAILABLE = False
    _CLIENT = None


def _a1_from_cookie(cookie: str) -> str:
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("a1="):
            return part[3:]
    return ""


def build_signed_headers(
    uri: str,
    cookie: str,
    payload: dict | None = None,
    params: dict | None = None,
) -> dict[str, str]:
    if not AVAILABLE:
        raise ImportError("xhshow 未安装")

    a1 = _a1_from_cookie(cookie)
    if not a1:
        raise ValueError("cookie 中没有 a1")

    client = _client()
    ts = time.time()
    if payload is not None:
        sig = client.sign_xs_post(
            uri=uri, a1_value=a1, payload=payload, timestamp=ts
        )
    else:
        sig = client.sign_xs_get(
            uri=uri, a1_value=a1, params=params or {}, timestamp=ts
        )

    # 兼容未来版本返回 dict / 对象的情况
    if isinstance(sig, dict):
        return {str(k): str(v) for k, v in sig.items() if str(k).lower().startswith("x-")}

    headers = {"x-s": str(sig), "x-t": str(int(ts * 1000))}
    if common := getattr(sig, "x_s_common", None):
        headers["x-s-common"] = str(common)
    return headers
