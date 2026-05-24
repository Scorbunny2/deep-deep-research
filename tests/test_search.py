from deep_research.search import DuckDuckGoSearch, FirecrawlSearch, SearchResult, create_search_client


def test_parse_firecrawl_item_prefers_metadata_source_url():
    item = FirecrawlSearch._parse_item(
        {
            "markdown": "# Content",
            "metadata": {
                "sourceURL": "https://example.com/source",
                "title": "Example",
                "description": "Description",
            },
        }
    )

    assert item.url == "https://example.com/source"
    assert item.markdown == "# Content"
    assert item.title == "Example"
    assert item.description == "Description"


def test_v2_web_rows_are_parseable():
    body = {
        "success": True,
        "data": {
            "web": [
                {
                    "url": "https://example.com",
                    "title": "Example",
                    "description": "Description",
                    "markdown": "# Example",
                }
            ]
        },
    }
    rows = body["data"]
    if isinstance(rows, dict):
        rows = rows.get("web") or rows.get("data") or []

    result = SearchResult(
        data=[FirecrawlSearch._parse_item(item) for item in rows if isinstance(item, dict)]
    )

    assert len(result.data) == 1
    assert result.data[0].url == "https://example.com"


def test_parse_duckduckgo_html_results():
    html = """
    <div class="result">
      <a class="result__a" href="/l/?uddg=https%3A%2F%2Fexample.com%2Fitem">Example Title</a>
      <a class="result__snippet">Useful search snippet.</a>
    </div>
    """

    result = SearchResult(data=DuckDuckGoSearch._parse_html(html, limit=5))

    assert len(result.data) == 1
    assert result.data[0].url == "https://example.com/item"
    assert result.data[0].title == "Example Title"
    assert result.data[0].description == "Useful search snippet."
    assert result.data[0].markdown == "Example Title\n\nUseful search snippet."


def test_search_client_factory_uses_configured_provider(monkeypatch):
    monkeypatch.setenv("SEARCH_PROVIDER", "firecrawl")
    assert isinstance(create_search_client(), FirecrawlSearch)

    monkeypatch.setenv("SEARCH_PROVIDER", "duckduckgo")
    assert isinstance(create_search_client(), DuckDuckGoSearch)
