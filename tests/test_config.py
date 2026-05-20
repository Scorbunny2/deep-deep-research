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
    ]:
        monkeypatch.delenv(name, raising=False)

    settings = get_settings()

    assert settings.openai_api_key is None
    assert settings.openai_base_url == "https://api.deepseek.com"
    assert settings.model == "deepseek-v4-flash"


def test_deepseek_env_precedence(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://example.test")

    settings = get_settings()

    assert settings.openai_api_key == "deepseek-key"
    assert settings.model == "deepseek-v4-pro"
    assert settings.openai_base_url == "https://example.test"
