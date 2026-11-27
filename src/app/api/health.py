"""健康检查与运行信息。"""
from fastapi import APIRouter

from ..config import get_settings
from ..core.signer.xhs_xs import AVAILABLE as XHSHOW_AVAILABLE
from ..models import db

router = APIRouter()


@router.get("/health")
async def health():
    return {
        "code": 0,
        "msg": "ok",
        "data": {
            "status": "ok",
            "stats": db.stats(),
            "xhs_signer": XHSHOW_AVAILABLE,
            "douyin_cookie": bool(get_settings().douyin_cookie),
            "xhs_cookie": bool(get_settings().xhs_cookie),
        },
    }
