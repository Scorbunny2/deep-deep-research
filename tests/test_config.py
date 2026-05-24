from deep_research.config import get_settings


def test_deepseek_defaults(monkeypatch):
    for name in [
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "OPENAI_KEY",
        "DEEPSEEK_BASE_URL",
        "OPENAI_BASE_URL",
        "OPENAI_ENDPOINT",
        "CUSTOM_MODEL",
        "DEEPSEEK_MODEL",
        "OPENAI_MODEL",
        "SEARCH_PROVIDER",
        "SEARCH_CONCURRENCY",
        "SEARCH_RESULTS_PER_QUERY",
        "DUCKDUCKGO_BASE_URL",
        "MAX_RESEARCH_BREADTH",
        "MAX_RESEARCH_DEPTH",
        "DEFAULT_RESEARCH_MODE",
    ]:
        monkeypatch.delenv(name, raising=False)

    settings = get_settings()

    assert settings.openai_api_key is None
    assert settings.openai_base_url == "https://api.deepseek.com"
    assert settings.model == "deepseek-v4-flash"
    assert settings.search_provider == "duckduckgo"
    assert settings.search_concurrency == 2
    assert settings.search_results_per_query == 8
    assert settings.max_research_breadth == 8
    assert settings.max_research_depth == 4
    assert settings.default_research_mode == "report"


def test_deepseek_env_precedence(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://example.test")

    settings = get_settings()

    assert settings.openai_api_key == "deepseek-key"
    assert settings.model == "deepseek-v4-pro"
    assert settings.openai_base_url == "https://example.test"


def test_research_caps_from_env(monkeypatch):
    monkeypatch.setenv("SEARCH_PROVIDER", "firecrawl")
    monkeypatch.setenv("SEARCH_CONCURRENCY", "5")
    monkeypatch.setenv("SEARCH_RESULTS_PER_QUERY", "12")
    monkeypatch.setenv("MAX_RESEARCH_BREADTH", "6")
    monkeypatch.setenv("MAX_RESEARCH_DEPTH", "3")
    monkeypatch.setenv("DEFAULT_RESEARCH_MODE", "answer")

    settings = get_settings()

    assert settings.search_provider == "firecrawl"
    assert settings.search_concurrency == 5
    assert settings.search_results_per_query == 12
    assert settings.max_research_breadth == 6
    assert settings.max_research_depth == 3
    assert settings.default_research_mode == "answer"
