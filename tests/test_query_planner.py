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


class PromptCaptureLLM:
    def __init__(self):
        self.prompt = ""

    async def generate_json(self, prompt, schema):
        self.prompt = prompt
        return SerpQueries.model_validate(
            {
                "queries": [
                    {
                        "query": "老D悬疑 老D 悬疑",
                        "researchGoal": "Exploratory search preserving the ambiguous user wording.",
                    }
                ]
            }
        )


class ContextEchoLLM:
    async def generate_json(self, prompt, schema):
        assert "Latest research goal:\n长安的荔枝里面科学常识分析" in prompt
        assert "Do not copy it into search queries" in prompt
        return SerpQueries.model_validate(
            {
                "queries": [
                    {
                        "query": "长安的荔枝 科学常识 荔枝运输 历史真实性",
                        "researchGoal": "考证小说中的荔枝运输科学常识",
                    }
                ]
            }
        )


class LongQueryLLM:
    async def generate_json(self, prompt, schema):
        return SerpQueries.model_validate(
            {
                "queries": [
                    {
                        "query": "荔枝 " + "历史报告片段 " * 80,
                        "researchGoal": "分析 " + "很长目标 " * 80,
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


def test_query_planner_prompt_handles_short_ambiguous_queries():
    llm = PromptCaptureLLM()
    planner = QueryPlanner(llm)

    asyncio.run(planner.plan("老D悬疑", breadth=3))

    assert "short, colloquial, or ambiguous" in llm.prompt
    assert "preserve the exact user wording" in llm.prompt
    assert "query and researchGoal" in llm.prompt


def test_query_planner_uses_context_without_treating_it_as_goal():
    planner = QueryPlanner(ContextEchoLLM())

    queries = asyncio.run(
        planner.plan(
            "最新研究问题: 长安的荔枝里面科学常识分析\n\n"
            "会话上下文摘要（仅用于理解指代和避免重复，不要直接当作搜索关键词）:\n"
            "助手: # 荔枝报告\nhttps://example.com/very/long/url\n2026 年价格分析",
            breadth=3,
        )
    )

    combined = " ".join(query.query for query in queries)
    assert "长安的荔枝" in combined
    assert "https://example.com" not in combined
    assert "2026 年价格分析" not in combined


def test_query_planner_clamps_llm_search_query_length():
    planner = QueryPlanner(LongQueryLLM())

    queries = asyncio.run(planner.plan("荔枝", breadth=1))

    assert len(queries[0].query) <= 180
    assert len(queries[0].research_goal) <= 120
