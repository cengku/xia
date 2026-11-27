"""全局配置。所有可调参数集中在此，通过 .env 覆盖。"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # src/

UA_MOBILE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
    "Mobile/15E148 Safari/604.1"
)
UA_DESKTOP = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class Settings(BaseSettings):
    # 同时读仓库根目录 .env 和 src/.env，后者优先级更高
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR.parent / ".env"), str(BASE_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 下载令牌的 HMAC 密钥，务必在生产环境替换
    secret_key: str = "dev-only-please-change-this-key"

    # 平台登录态（留空时尝试游客态解析）
    douyin_cookie: str = ""
    xhs_cookie: str = ""

    # 解析结果缓存秒数
    cache_ttl: int = 86400
    # 下载令牌有效期
    token_ttl: int = 600

    # 并发上限（打包下载用）
    max_concurrency: int = 4
    # 单平台最小请求间隔（小红书风控敏感，见方案 §8.4）
    douyin_min_interval: float = 0.35
    xhs_min_interval: float = 1.0

    http_timeout: float = 20.0
    enable_raw: bool = False
    log_level: str = "INFO"
    alert_webhook: str = ""

    data_dir: Path = BASE_DIR / "data"
    static_dir: Path = BASE_DIR / "app" / "static"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "app.db"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.tmp_dir.mkdir(parents=True, exist_ok=True)
    return s
