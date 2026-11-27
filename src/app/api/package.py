"""多文件打包下载：边下边写 ZIP，不占内存；后台异步构建，前端轮询。"""
import asyncio
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..adapters.registry import get_adapter
from ..config import UA_MOBILE, get_settings
from ..core.errors import BizError
from ..core.http import get_client
from ..models import db
from ..models.schema import ParseResult
from ..services import _filenames

router = APIRouter()

_JOBS: dict[str, dict] = {}
JOB_TTL = 600


class PackageRequest(BaseModel):
    task_id: str | None = None
    task_ids: list[str] | None = None
    indexes: list[int] | None = None
    # 批量时每个作品各选各的：{task_id: [媒体序号]}
    selection: dict[str, list[int]] | None = None


def _cleanup() -> None:
    cutoff = time.time() - JOB_TTL
    for job_id, job in list(_JOBS.items()):
        if job["created"] < cutoff:
            path = job.get("path")
            if path:
                Path(path).unlink(missing_ok=True)
            _JOBS.pop(job_id, None)


async def _download_one(url: str, referer: str, dest: Path) -> None:
    client = get_client()
    async with client.stream(
        "GET",
        url,
        headers={
            "User-Agent": UA_MOBILE,
            "Referer": referer,
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        },
    ) as resp:
        if resp.status_code >= 400:
            raise RuntimeError(f"上游 {resp.status_code}")
        # 上游有时回 200 但内容是错误页或空体，别把空文件塞进 ZIP
        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/html" in ctype:
            raise RuntimeError("上游返回了网页而不是文件")
        total = 0
        with dest.open("wb") as fh:
            async for chunk in resp.aiter_raw(chunk_size=128 * 1024):
                fh.write(chunk)
                total += len(chunk)
        if total == 0:
            dest.unlink(missing_ok=True)
            raise RuntimeError("上游返回空内容")


async def _build(job_id: str, items: list[tuple[str, str, str]]) -> None:
    """items 里每项是 (文件名, 上游地址, Referer)，批量时可能跨平台，Referer 不能共用。"""
    settings = get_settings()
    zip_path = settings.tmp_dir / f"{job_id}.zip"
    sem = asyncio.Semaphore(max(1, settings.max_concurrency))

    async def worker(name: str, url: str, referer: str, seq: int):
        async with sem:
            part = settings.tmp_dir / f"{job_id}_{seq}.part"
            await _download_one(url, referer, part)
            return name, part

    try:
        results = await asyncio.gather(
            *[worker(name, url, ref, i) for i, (name, url, ref) in enumerate(items)],
            return_exceptions=True,
        )
        done = [r for r in results if not isinstance(r, Exception)]
        if not done:
            raise RuntimeError("全部文件下载失败，可能是链接已过期")

        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as archive:
            for name, part in done:
                archive.write(part, arcname=name)
                part.unlink(missing_ok=True)

        failed_names = [
            items[i][0] for i, r in enumerate(results) if isinstance(r, Exception)
        ]
        _JOBS[job_id].update(
            status="done",
            path=str(zip_path),
            size=zip_path.stat().st_size,
            failed=len(failed_names),
            failed_names=failed_names[:10],
        )
    except Exception as exc:  # noqa: BLE001
        _JOBS[job_id].update(status="failed", error=str(exc))
    finally:
        # 成功或失败都别留残片
        for leftover in settings.tmp_dir.glob(f"{job_id}_*.part"):
            leftover.unlink(missing_ok=True)


def _dedupe(names: list[str]) -> list[str]:
    """不同作品可能撞名（尤其标题相同），ZIP 里必须唯一。"""
    seen: dict[str, int] = {}
    out: list[str] = []
    for name in names:
        if name not in seen:
            seen[name] = 1
            out.append(name)
            continue
        seen[name] += 1
        stem, dot, ext = name.rpartition(".")
        out.append(f"{stem}_{seen[name]}.{ext}" if dot else f"{name}_{seen[name]}")
    return out


@router.post("/package")
async def create_package(body: PackageRequest):
    _cleanup()

    # 三种入参形态，统一成 {task_id: 选中序号集合 or None(全量)}
    if body.selection:
        per_task: dict[str, set[int] | None] = {
            tid: set(idxs) for tid, idxs in body.selection.items()
        }
    else:
        ids = body.task_ids or ([body.task_id] if body.task_id else [])
        if not ids:
            raise BizError(2001, "缺少解析记录")
        if len(ids) == 1 and body.indexes is not None:
            per_task = {ids[0]: set(body.indexes)}
        else:
            per_task = {tid: None for tid in ids}

    picked: list[tuple[str, str, str]] = []
    for task_id, wanted in per_task.items():
        task = db.get_task(task_id)
        if not task or not task.get("result_json"):
            raise BizError(2001, "解析记录不存在或已过期，请重新解析")
        result = ParseResult.model_validate_json(task["result_json"])
        adapter = get_adapter(result.platform)
        names = _filenames(result)
        for i, media in enumerate(result.medias):
            if wanted is not None and media.index not in wanted:
                continue
            picked.append((names[i], media.url, adapter.referer))

    if not picked:
        raise BizError(1003, "没有选中任何文件")

    unique_names = _dedupe([name for name, _, _ in picked])
    items = [
        (unique_names[i], url, ref) for i, (_, url, ref) in enumerate(picked)
    ]

    job_id = uuid.uuid4().hex[:16]
    _JOBS[job_id] = {
        "status": "building",
        "created": time.time(),
        "count": len(items),
        "path": None,
        "error": None,
    }
    asyncio.create_task(_build(job_id, items))
    return {"code": 0, "msg": "ok", "data": {"job_id": job_id, "count": len(items)}}


@router.get("/pkg/{job_id}/status")
async def package_status(job_id: str):
    job = _JOBS.get(job_id)
    if not job:
        raise BizError(2001, "打包任务不存在或已过期")
    return {
        "code": 0,
        "msg": "ok",
        "data": {
            "status": job["status"],
            "count": job["count"],
            "size": job.get("size"),
            "failed": job.get("failed", 0),
            "failed_names": job.get("failed_names") or [],
            "error": job.get("error"),
        },
    }


@router.get("/pkg/{job_id}/file")
async def package_file(job_id: str):
    job = _JOBS.get(job_id)
    if not job or job["status"] != "done":
        raise BizError(2001, "打包尚未完成")
    path = Path(job["path"])
    if not path.exists():
        raise BizError(2001, "文件已清理，请重新打包")
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"media_{job_id[:8]}.zip",
    )
