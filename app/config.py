from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    database_path: Path = ROOT / "data" / "expim.sqlite3"
    database_timeout: float = 5.0
    host: str = "127.0.0.1"
    port: int = 8000

    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")
