import asyncio

from deep_research.agents.entity_coverage import extract_named_entities
from deep_research.agents.query_planner import QueryPlanner
from deep_research.schemas import SerpQueries


class MissingEntityLLM:
    async def generate_json(self, prompt, schema):
        assert schema is SerpQueries
        return SerpQueries.model_validate(
            {
                "queries": [
                    {
                        "query": "LangGraph CrewAI production comparison",
                        "researchGoal": "Compare two frameworks",
                    }
                ]
            }
        )


def test_extract_named_entities_from_technical_query():
    entities = extract_named_entities(
        "比较 LangGraph、CrewAI、AutoGen、OpenAI Agents SDK、vLLM 和 llama.cpp"
    )

    assert "LangGraph" in entities
    assert "CrewAI" in entities
    assert "AutoGen" in entities
    assert "OpenAI Agents SDK" in entities
    assert "vLLM" in entities
    assert "llama.cpp" in entities


def test_extract_named_entities_from_chinese_topic_structure():
    entities = extract_named_entities(
        "请系统研究 2025-2026 年 AI Agent 框架的发展趋势，重点比较 "
        "LangGraph、OpenAI Agents SDK、CrewAI、AutoGen、Temporal durable workflow "
        "这几类方案。请分析它们在编排方式、状态管理、工具调用上的差异。"
    )

    assert "2025-2026 年" in entities
    assert "LangGraph" in entities
    assert "OpenAI Agents SDK" in entities
    assert "CrewAI" in entities
    assert "AutoGen" in entities
    assert "Temporal durable workflow" in entities


def test_extract_named_entities_from_chinese_quoted_terms():
    entities = extract_named_entities(
        "比较《上下文压缩》、“共享记忆”、Red-Blue 对抗降噪机制在长对话系统中的作用"
    )

    assert "上下文压缩" in entities
    assert "共享记忆" in entities
    assert "Red-Blue" in entities


def test_query_planner_injects_missing_explicit_entities():
    planner = QueryPlanner(MissingEntityLLM())

    queries = asyncio.run(
        planner.plan(
            "比较 LangGraph、CrewAI、AutoGen、OpenAI Agents SDK 在生产 Deep Research Agent 中的差异",
            breadth=2,
        )
    )

    combined = " ".join(query.query for query in queries)
    assert "LangGraph" in combined
    assert "CrewAI" in combined
    assert "AutoGen" in combined
    assert "OpenAI Agents SDK" in combined
