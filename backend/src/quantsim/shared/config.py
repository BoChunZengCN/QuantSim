from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "quantsim-api"
    environment: str = "development"
    kafka_bootstrap_servers: str = "redpanda:9092"
    clickhouse_url: str = "http://clickhouse:8123"
    redis_url: str = "redis://redis:6379/0"
    database_path: Path = Path("data/quantsim.db")
    backup_dir: Path = Path("data/backups")

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
