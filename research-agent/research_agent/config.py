"""Settings come from environment variables (optionally loaded from .env)."""
import os
from pathlib import Path

from pydantic import BaseModel, Field


class Settings(BaseModel):
    anthropic_api_key: str = Field(default="", repr=False)  # repr=False keeps it out of logs
    research_model: str = "claude-sonnet-5-6"
    db_path: str = "research.db"
    max_searches: int = Field(10, ge=1, le=50)
    max_fetches: int = Field(20, ge=1, le=100)
    max_llm_calls: int = Field(40, ge=3, le=200)
    max_seconds: float = Field(300, gt=0, le=1800)
    max_retries: int = Field(2, ge=0, le=5)


def load_dotenv(path: str = ".env") -> None:
    file = Path(path)
    if not file.is_file():
        return
    for line in file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def get_settings() -> Settings:
    load_dotenv()
    # Invalid values raise here, at startup, instead of halfway through a run.
    return Settings(**{n: os.environ[n.upper()] for n in Settings.model_fields if os.environ.get(n.upper())})
