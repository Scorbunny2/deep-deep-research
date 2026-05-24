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

    search_provider: str
    search_concurrency: int
    search_results_per_query: int

    firecrawl_api_key: str | None
    firecrawl_base_url: str
    firecrawl_api_version: str

    duckduckgo_base_url: str

    context_size: int
    max_research_breadth: int
    max_research_depth: int
    default_research_mode: str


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
        search_provider=os.getenv("SEARCH_PROVIDER", "duckduckgo").strip().lower(),
        search_concurrency=_int_env(
            "SEARCH_CONCURRENCY",
            _int_env("FIRECRAWL_CONCURRENCY", 2),
        ),
        search_results_per_query=_int_env("SEARCH_RESULTS_PER_QUERY", 8),
        firecrawl_api_key=os.getenv("FIRECRAWL_API_KEY") or os.getenv("FIRECRAWL_KEY"),
        firecrawl_base_url=os.getenv("FIRECRAWL_BASE_URL", "https://api.firecrawl.dev"),
        firecrawl_api_version=os.getenv("FIRECRAWL_API_VERSION", "v2"),
        duckduckgo_base_url=os.getenv("DUCKDUCKGO_BASE_URL", "https://html.duckduckgo.com/html/"),
        context_size=_int_env("CONTEXT_SIZE", 128_000),
        max_research_breadth=_int_env("MAX_RESEARCH_BREADTH", 8),
        max_research_depth=_int_env("MAX_RESEARCH_DEPTH", 4),
        default_research_mode=os.getenv("DEFAULT_RESEARCH_MODE", "report"),
    )
