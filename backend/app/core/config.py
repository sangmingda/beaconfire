"""应用配置。

所有可配置项集中在此，业务代码不得直接读环境变量。
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
VAR_DIR = BACKEND_DIR / "var"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "beaconfire"
    app_mode: str = "demo"  # demo | live
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"

    # 本地默认 SQLite；Linux Compose 用 postgresql+asyncpg://...
    database_url: str = f"sqlite+aiosqlite:///{(VAR_DIR / 'beaconfire.db').as_posix()}"
    db_echo: bool = False

    # 外部依赖后端选择：local 表示内置确定性实现，不需要真实服务
    llm_backend: str = "rule"
    plane_backend: str = "local"
    memory_backend: str = "local"

    llm_timeout_s: float = 30.0
    llm_temperature: float = 0.2

    default_workspace_slug: str = "beaconfire"
    draft_ttl_hours: int = 24
    memory_dedup_similarity: float = 0.92
    memory_search_top_k: int = 10
    memory_top_k_max: int = 50
    webhook_max_attempts: int = 5
    algorithm_version: str = "risk-score/v1"

    @property
    def is_demo(self) -> bool:
        return self.app_mode != "live"


@lru_cache
def get_settings() -> Settings:
    VAR_DIR.mkdir(parents=True, exist_ok=True)
    return Settings()
