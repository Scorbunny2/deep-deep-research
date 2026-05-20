from deep_research.text import trim_prompt, unique


def test_unique_strips_and_preserves_order():
    assert unique([" a ", "a", "", "b"]) == ["a", "b"]


def test_trim_prompt_keeps_short_text():
    assert trim_prompt("short text", 1) == "short text"
