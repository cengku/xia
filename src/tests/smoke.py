"""冒烟测试：不依赖平台链接，验证「令牌签发 -> 流式代理 -> ZIP 打包」整条链路。

前置：服务已在 127.0.0.1:8000 运行。
    python tests/smoke.py
"""
import asyncio
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.models import db  # noqa: E402
from app.models.schema import Media, ParseResult  # noqa: E402
from app.services import to_public  # noqa: E402

BASE = "http://127.0.0.1:8000"
SAMPLES = [
    "https://www.python.org/static/img/python-logo.png",
    "https://www.python.org/static/img/python-logo@2x.png",
    "https://www.python.org/static/img/python-logo-large.png",
]


def build_fixture() -> ParseResult:
    medias = [
        Media(type="image", url=url, ext="png", quality="origin", index=i)
        for i, url in enumerate(SAMPLES)
    ]
    return ParseResult(
        platform="douyin",
        content_id="smoke-test-001",
        content_type="image",
        title="冒烟测试素材",
        desc="用于验证代理与打包链路",
        author_name="tester",
        author_id="1",
        medias=medias,
        parsed_at=int(time.time()),
    )


async def main() -> int:
    db.init_db()
    result = build_fixture()
    task_id = db.save_success(result.platform, result.content_id, "smoke://local", result)
    public = to_public(result, "https://www.python.org/", task_id)
    print(f"task_id={task_id}  媒体 {len(public.medias)} 个")

    async with httpx.AsyncClient(timeout=60) as client:
        # 1) 单文件代理
        first = public.medias[0]
        print(f"\n[1] 下载代理 {first.url[:50]}…")
        resp = await client.get(BASE + first.url)
        print(f"    status={resp.status_code} type={resp.headers.get('content-type')} "
              f"len={len(resp.content)}")
        print(f"    disposition={resp.headers.get('content-disposition', '')[:70]}")
        assert resp.status_code == 200 and len(resp.content) > 1000, "代理下载失败"

        # 2) Range 透传
        print("\n[2] Range 断点续传")
        resp2 = await client.get(BASE + first.url, headers={"Range": "bytes=0-1023"})
        print(f"    status={resp2.status_code} len={len(resp2.content)} "
              f"range={resp2.headers.get('content-range')}")
        assert resp2.status_code == 206, f"期望 206，实际 {resp2.status_code}"

        # 3) 过期/篡改令牌
        print("\n[3] 篡改令牌应被拒绝")
        bad = first.url[:-3] + "000"
        resp3 = await client.get(BASE + bad)
        body = resp3.json()
        print(f"    code={body.get('code')} msg={body.get('msg')}")
        assert body.get("code") == 2001, "篡改令牌未被拦截"

        # 4) 打包
        print("\n[4] 打包 ZIP")
        created = (await client.post(
            f"{BASE}/api/package", json={"task_id": task_id}
        )).json()
        assert created["code"] == 0, created
        job_id = created["data"]["job_id"]

        for _ in range(40):
            await asyncio.sleep(0.5)
            status = (await client.get(f"{BASE}/api/pkg/{job_id}/status")).json()
            if status["data"]["status"] != "building":
                break
        print(f"    status={status['data']['status']} size={status['data'].get('size')}")
        assert status["data"]["status"] == "done", status

        zip_resp = await client.get(f"{BASE}/api/pkg/{job_id}/file")
        print(f"    zip status={zip_resp.status_code} len={len(zip_resp.content)}")
        assert zip_resp.status_code == 200 and zip_resp.content[:2] == b"PK"

        # 5) 缓存命中
        print("\n[5] 缓存命中")
        cached = db.get_cached(result.platform, result.content_id)
        print(f"    cached={'yes' if cached else 'no'}  title={cached.title if cached else '-'}")
        assert cached is not None

    print("\n全部通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
