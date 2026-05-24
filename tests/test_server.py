import asyncio

import deep_research.server_logic as server_logic
from deep_research.server import _compose_chat_prompt, _plan_preview_steps, _plan_research
from deep_research.server_models import ResearchPlanDecision


def test_server_plans_research_with_config_caps(monkeypatch):
    monkeypatch.setenv("MAX_RESEARCH_BREADTH", "3")
    monkeypatch.setenv("MAX_RESEARCH_DEPTH", "1")

    plan = _plan_research(
        "请系统研究 2025-2026 年 AI Agent 框架趋势，比较 LangGraph、CrewAI、AutoGen"
    )

    assert plan.breadth == 3
    assert plan.depth == 1
    assert plan.mode == "report"


def test_server_default_plan_allows_more_research_steps(monkeypatch):
    monkeypatch.setenv("MAX_RESEARCH_BREADTH", "8")
    monkeypatch.setenv("MAX_RESEARCH_DEPTH", "4")

    plan = _plan_research(
        "请系统研究 2025-2026 年 AI Agent 框架趋势，比较 LangGraph、CrewAI、AutoGen、OpenAI Agents SDK 的差异、证据和选型建议"
    )

    assert plan.breadth == 8
    assert plan.depth == 4


def test_plan_preview_steps_explain_research_before_running(monkeypatch):
    monkeypatch.setenv("MAX_RESEARCH_BREADTH", "8")
    monkeypatch.setenv("MAX_RESEARCH_DEPTH", "4")
    query = "比较 LangGraph、CrewAI、AutoGen 的差异和选型建议"
    plan = _plan_research(query)
    steps = _plan_preview_steps(query, plan)

    assert any("比较对象" in step for step in steps)
    assert any("递归" in step for step in steps)


def test_planner_asks_clarifying_questions_for_vague_research(monkeypatch):
    class FakePlannerLLM:
        async def generate_json(self, prompt, schema):
            assert schema is ResearchPlanDecision
            assert "何时需要澄清" in prompt
            return ResearchPlanDecision(
                needsClarification=True,
                questions=["你想研究的具体产品类别是什么？", "预算和使用场景是什么？"],
            )

    monkeypatch.setattr(server_logic, "LLM", FakePlannerLLM)

    decision = asyncio.run(server_logic.plan_research_with_clarification("推荐买什么", ""))

    assert decision.needsClarification is True
    assert decision.questions


def test_planner_returns_user_facing_plan_without_internal_params(monkeypatch):
    class FakePlannerLLM:
        async def generate_json(self, prompt, schema):
            return ResearchPlanDecision(
                needsClarification=False,
                planTitle="荔枝研究计划",
                planSummary="研究荔枝的生物学、营养和市场信息。",
                steps=[
                    "收集荔枝的基本生物学与栽培信息来源。",
                    "调查荔枝的营养成分与健康效益研究。",
                    "整理并引用权威中文与英文参考文献与数据来源。",
                ],
                rewrittenQuery="系统研究荔枝，覆盖生物学、营养和市场信息。",
                suggestedBreadth=3,
                suggestedDepth=1,
                suggestedMode="report",
            )

    monkeypatch.setattr(server_logic, "LLM", FakePlannerLLM)

    decision = asyncio.run(server_logic.plan_research_with_clarification("荔枝", ""))

    assert decision.needsClarification is False
    assert decision.planTitle == "荔枝研究计划"
    assert decision.suggestedBreadth == 3
    assert decision.suggestedDepth == 1
    assert all("组搜索" not in step and "层递归" not in step for step in decision.steps)


def test_research_plan_uses_llm_suggested_budget(monkeypatch):
    monkeypatch.setenv("MAX_RESEARCH_BREADTH", "8")
    monkeypatch.setenv("MAX_RESEARCH_DEPTH", "4")
    decision = ResearchPlanDecision(
        needsClarification=False,
        suggestedBreadth=3,
        suggestedDepth=1,
        suggestedMode="report",
    )

    plan = server_logic.research_plan_from_decision(decision, "荔枝")

    assert plan.breadth == 3
    assert plan.depth == 1
    assert plan.mode == "report"


def test_chat_prompt_combines_session_context_and_long_term_memory():
    prompt = _compose_chat_prompt(
        "所以买什么？",
        "用户: 调研二手 iPhone\n助手: 建议优先买有保修的 iPhone 15。",
        "[episode:fts] 过去研究认为 iPhone 15 性价比更稳定。",
    )

    assert "当前会话上下文" in prompt
    assert "显式提供的补充记忆" in prompt
    assert "有保修的 iPhone 15" in prompt
    assert "iPhone 15 性价比" in prompt


def test_chat_prompt_stays_inside_current_session_by_default():
    prompt = _compose_chat_prompt(
        "所以最推荐我买什么？",
        "用户: 调研二手 iPhone\n助手: 二手 iPhone 优先考虑 iPhone 15 标准版。",
        "",
    )

    assert "当前会话上下文" in prompt
    assert "不要引用其他聊天" in prompt
    assert "iPhone 15 标准版" in prompt
    assert "荔枝" not in prompt


def test_chat_prompt_includes_session_summary_block():
    prompt = _compose_chat_prompt(
        "继续",
        "会话摘要:\n用户关注二手 iPhone。\n\n最近消息:\n用户: 所以买什么？",
        "",
    )

    assert "当前会话上下文" in prompt
    assert "会话摘要" in prompt
    assert "用户关注二手 iPhone" in prompt
