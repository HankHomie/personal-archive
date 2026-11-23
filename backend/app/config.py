from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Personal Archive"
    version: str = "0.3.3"
    host: str = "127.0.0.1"
    api_port: int = 8000
    log_level: str = "INFO"
    data_dir: Path = Path("./runtime/data")
    archive_dir: Path = Path("./archive")
    database_url: str = "sqlite:///./runtime/data/personal-archive.db"
    worker_poll_seconds: float = 5.0
    max_upload_bytes: int = 10 * 1024 * 1024 * 1024

    model_config = SettingsConfigDict(
        env_prefix="PA_",
        env_file=".env",
        extra="ignore",
    )

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.archive_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
