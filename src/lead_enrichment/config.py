from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment or .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"

    serper_api_key: str | None = None
    proxies_file: Path | None = None
    proxy_list: str = ""

    lead_db_path: Path = Path("data/leads.db")
    scraper_timeout_sec: float = 15.0
    scraper_concurrency: int = 5
    max_pages_per_domain: int = 4
    verify_mx: bool = True

    icp_target_description: str = (
        "B2B agencies, SaaS, logistics, e-commerce, and service firms that benefit from "
        "custom web scraping, AI workflow automation, or lead data pipelines."
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
