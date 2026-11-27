"""自检脚本：验证依赖、签名、Cookie 与完整解析链路。

用法：
    python selftest.py                       # 只检查环境
    python selftest.py "分享链接或整段文案"    # 跑完整解析
    python selftest.py "链接" --json          # 输出原始 JSON
"""
import asyncio
import json
import sys

from app.config import get_settings
from app.core.cookie_pool import get_pool
from app.core.linker import normalize
from app.models import db
from app.services import parse_text


def _dep(name: str) -> str:
    try:
        mod = __import__(name)
        return getattr(mod, "__version__", "ok")
    except Exception:  # noqa: BLE001
        return "缺失"


def check_env() -> None:
    s = get_settings()
    from app.core.signer.douyin_abogus import AVAILABLE as ABOGUS
    from app.core.signer.xhs_xs import AVAILABLE as XSHOW

    print("=" * 56)
    print("环境检查")
    print("=" * 56)
    for name in ("fastapi", "uvicorn", "httpx", "pydantic"):
        print(f"  {name:12} {_dep(name)}")
    print(f"  {'playwright':12} {_dep('playwright')}")
    print(f"  {'a_bogus':12} {'可用' if ABOGUS else '不可用（pip install f2）'}")
    print(f"  {'xhs 签名':12} {'可用' if XSHOW else '不可用（pip install git+https://github.com/Cloxl/xhshow.git）'}")
    print(f"  {'抖音 cookie':12} {'已配置' if s.douyin_cookie else '未配置'}")
    print(f"  {'小红书 cookie':12} {'已配置' if s.xhs_cookie else '未配置'}")
    print(f"  {'数据目录':12} {s.data_dir}")
    print(f"  {'数据库':12} {s.db_path} {'存在' if s.db_path.exists() else '待初始化'}")

    pool = get_pool()
    ready = pool.status()
    if ready:
        print(f"  {'cookie 池':12} {json.dumps(ready, ensure_ascii=False)}")
    print()


async def run(text: str, as_json: bool) -> int:
    db.init_db()
    try:
        link = await normalize(text)
        print(f"链接识别  {link.platform}  id={link.content_id}  token={link.xsec_token[:10] or '-'}")
    except Exception as exc:  # noqa: BLE001
        print(f"链接识别失败：{exc}")
        return 2

    try:
        data = await parse_text(text)
    except Exception as exc:  # noqa: BLE001
        print(f"解析失败：{exc}")
        return 3

    if as_json:
        print(json.dumps(data.model_dump(), ensure_ascii=False, indent=2))
        return 0

    print()
    print(f"标题      {data.title}")
    print(f"作者      {data.author_name}")
    print(f"类型      {data.content_type}   缓存命中={data.from_cache}")
    print(f"状态      {json.dumps(data.stats, ensure_ascii=False)}")
    print(f"媒体      {len(data.medias)} 个")
    for m in data.medias:
        size = f"{m.size / 1048576:.1f}MB" if m.size else "-"
        flag = " [实况]" if m.is_live_photo else ""
        print(f"  {m.index:>2} {m.type:5} {str(m.quality or '-'):8} {size:>8} {m.filename}{flag}")
    print()
    print("下载地址示例（浏览器可直接打开）：")
    if data.medias:
        print(f"  http://127.0.0.1:8000{data.medias[0].url}")
    return 0


def main() -> int:
    check_env()
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("未提供链接，环境检查结束。")
        print('用法：python selftest.py "https://v.douyin.com/xxxx/"')
        return 0
    return asyncio.run(run(args[0], "--json" in sys.argv))


if __name__ == "__main__":
    raise SystemExit(main())
