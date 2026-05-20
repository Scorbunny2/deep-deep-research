from __future__ import annotations

import os
from dataclasses import dataclass


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    openai_base_url: str | None
    model: str

    firecrawl_api_key: str | None
    firecrawl_base_url: str
    firecrawl_api_version: str
    firecrawl_concurrency: int

    context_size: int


def get_settings() -> Settings:
    return Settings(
        openai_api_key=(
            os.getenv("DEEPSEEK_API_KEY")
            or os.getenv("OPENAI_API_KEY")
            or os.getenv("OPENAI_KEY")
        ),
        openai_base_url=(
            os.getenv("DEEPSEEK_BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
            or os.getenv("OPENAI_ENDPOINT")
            or "https://api.deepseek.com"
        ),
        model=os.getenv("CUSTOM_MODEL")
        or os.getenv("DEEPSEEK_MODEL")
        or os.getenv("OPENAI_MODEL")
        or "deepseek-v4-flash",
        firecrawl_api_key=os.getenv("FIRECRAWL_API_KEY") or os.getenv("FIRECRAWL_KEY"),
        firecrawl_base_url=os.getenv("FIRECRAWL_BASE_URL", "https://api.firecrawl.dev"),
        firecrawl_api_version=os.getenv("FIRECRAWL_API_VERSION", "v2"),
        firecrawl_concurrency=_int_env("FIRECRAWL_CONCURRENCY", 2),
        context_size=_int_env("CONTEXT_SIZE", 128_000),
    )
