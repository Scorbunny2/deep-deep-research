from deep_research.search import FirecrawlSearch
from deep_research.search import SearchResult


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
