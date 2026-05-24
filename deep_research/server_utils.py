from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .models import ResearchState
from .text import unique


def sources_from_state(state: ResearchState | None) -> list[dict[str, Any]]:
    if state is None:
        return []

    sources: list[dict[str, Any]] = []
    seen: set[str] = set()
    for chunk in state.evidence:
        url = chunk.source_url or ""
        key = url or chunk.source_title or chunk.claim
        if not key or key in seen:
            continue
        seen.add(key)
        sources.append(
            {
                "url": url,
                "title": chunk.source_title or url or "Untitled source",
                "claim": chunk.claim,
                "quote": chunk.quote,
                "confidence": chunk.confidence,
                "quality": chunk.source_quality,
            }
        )

    if not sources:
        sources = [
            {"url": url, "title": url, "claim": "", "quote": "", "confidence": ""}
            for url in unique(state.visited_urls)
        ]
    return sources[:20]


def failed_queries_payload(state: ResearchState | None) -> list[dict[str, Any]]:
    if state is None:
        return []
    return [asdict(item) for item in state.failed_queries]


def user_error_message(exc: Exception) -> str:
    if isinstance(exc, RuntimeError) and "JSON" in str(exc):
        return "模型返回格式异常，系统已尝试修复但仍未成功。请点击更新重试，或换一个更明确的问题。"
    if "402" in str(exc) and "Payment" in str(exc):
        return "搜索服务额度或付费状态异常，当前无法获取网页资料。请检查搜索服务配置后重试。"
    return str(exc) or "研究过程中发生错误，请稍后重试。"
