from __future__ import annotations

from urllib.parse import urlparse


SOCIAL_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "instagram.com",
    "facebook.com",
    "linkedin.com",
    "reddit.com",
    "x.com",
    "twitter.com",
)


def classify_source(url: str | None) -> tuple[str, float]:
    if not url:
        return "unknown", 0.4
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if not host:
        return "unknown", 0.4
    if host.endswith("github.com"):
        return "github", 0.82
    if host.endswith("arxiv.org") or host.endswith("doi.org"):
        return "paper", 0.9
    if "/docs" in url or host.startswith("docs.") or "documentation" in url:
        return "official_docs", 0.9
    if host.endswith(".gov") or host.endswith(".edu"):
        return "institutional", 0.86
    if any(host.endswith(domain) for domain in SOCIAL_DOMAINS):
        return "social", 0.35
    if "medium.com" in host or "substack.com" in host or "dev.to" in host:
        return "blog", 0.55
    return "web", 0.65
