"""解析接口。"""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from ..adapters.registry import list_platforms
from ..core.errors import BizError
from ..services import parse_text

router = APIRouter()

MAX_BATCH = 20


class ParseRequest(BaseModel):
    url: str = Field(..., description="分享链接或整段分享文案")
    force_refresh: bool = False


class BatchRequest(BaseModel):
    urls: list[str] = Field(..., description="多条链接或分享文案")
    force_refresh: bool = False


@router.post("/parse")
async def parse(body: ParseRequest):
    if not body.url.strip():
        raise BizError(1001)
    data = await parse_text(body.url, body.force_refresh)
    return {"code": 0, "msg": "ok", "data": data.model_dump()}


@router.post("/parse/batch")
async def parse_batch(body: BatchRequest):
    """多条链接依次解析。

    刻意串行：小红书对同 IP 并发很敏感，抖音也别连着打。
    单条失败只影响自己，其余照常返回，前端按条展示失败原因。
    """
    texts = [t.strip() for t in body.urls if t and t.strip()]
    if not texts:
        raise BizError(1001)
    if len(texts) > MAX_BATCH:
        raise BizError(1001, f"一次最多 {MAX_BATCH} 条，当前 {len(texts)} 条")

    items: list[dict] = []
    for text in texts:
        try:
            data = await parse_text(text, body.force_refresh)
            items.append({"input": text[:200], "ok": True, "data": data.model_dump()})
        except BizError as exc:
            items.append({"input": text[:200], "ok": False, "code": exc.code, "msg": exc.msg})
        except Exception as exc:  # noqa: BLE001
            items.append(
                {"input": text[:200], "ok": False, "code": 5000, "msg": str(exc)[:200]}
            )

    ok = sum(1 for i in items if i["ok"])
    return {
        "code": 0,
        "msg": "ok",
        "data": {"total": len(items), "ok": ok, "failed": len(items) - ok, "items": items},
    }


@router.get("/platforms")
async def platforms():
    return {"code": 0, "msg": "ok", "data": list_platforms()}
