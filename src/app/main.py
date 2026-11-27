"""应用入口。"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import download, health, package, parse
from .config import get_settings
from .core.errors import BizError
from .core.http import close_client
from .models import db

logging.basicConfig(
    level=getattr(logging, get_settings().log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    log.info("database ready at %s", get_settings().db_path)
    yield
    await close_client()


app = FastAPI(title="多平台素材提取", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(BizError)
async def handle_biz(request: Request, exc: BizError):
    log.warning("biz error %s on %s", exc, request.url.path)
    return JSONResponse({"code": exc.code, "msg": exc.msg, "data": None})


@app.exception_handler(Exception)
async def handle_unexpected(request: Request, exc: Exception):
    log.exception("unexpected error on %s", request.url.path)
    return JSONResponse(
        {"code": 5000, "msg": "服务器内部错误", "data": None}, status_code=500
    )


app.include_router(parse.router, prefix="/api", tags=["parse"])
app.include_router(download.router, prefix="/api", tags=["download"])
app.include_router(package.router, prefix="/api", tags=["package"])
app.include_router(health.router, prefix="/api", tags=["health"])

# 静态页面必须最后挂载，否则会吃掉 /api 路由
app.mount("/", StaticFiles(directory=str(get_settings().static_dir), html=True), name="static")
