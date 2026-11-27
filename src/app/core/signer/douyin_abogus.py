"""抖音 a_bogus 签名封装。

从 f2（PyPI 可装）复用成熟的纯 Python 实现，不自行逆向：
    pip install f2

未安装时 AVAILABLE=False，适配器自动跳过 web detail 通道，降级到分享页。
签名算法失效时只需升级 f2 或替换本文件（方案 §8.1）。
"""
import random
import string

try:
    from f2.utils.abogus import ABogus

    AVAILABLE = True
except Exception:  # noqa: BLE001
    ABogus = None  # type: ignore[assignment]
    AVAILABLE = False

DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def sign_query(query: str, ua: str = DEFAULT_UA) -> str:
    """输入 urlencoded 查询串，返回带上 a_bogus 的完整查询串。"""
    if not AVAILABLE:
        raise ImportError("f2 未安装，无法生成 a_bogus")
    bogus = ABogus(user_agent=ua, fp="")
    signed, _, _ = bogus.generate_abogus(query)
    return signed


def random_mstoken(length: int = 128) -> str:
    alphabet = string.ascii_letters + string.digits + "-_"
    return "".join(random.choice(alphabet) for _ in range(length))
