from __future__ import annotations

from typing import Literal

from .config import get_settings
from .llm import LLM
from .server_models import ResearchPlan, ResearchPlanDecision

RESEARCH_CONTEXT_LIMIT = 1800


def compose_research_query(query: str, context: str) -> str:
    if not context:
        return query
    context = context[-RESEARCH_CONTEXT_LIMIT:]
    return (
        f"最新研究问题: {query}\n\n"
        "会话上下文摘要（仅用于理解指代和避免重复，不要直接当作搜索关键词）:\n"
        f"{context}"
    )


def plan_preview_steps(query: str, plan: ResearchPlan) -> list[str]:
    compact = " ".join(query.split())
    steps = [
        "确认研究范围、关键对象和已有上下文。",
        f"规划最多 {plan.breadth} 组搜索方向，并按证据强弱继续追问。",
        f"递归研究最多 {plan.depth} 层，补齐事实、引用和反例。",
        "综合结论、来源和不确定性，生成可核查报告。",
    ]
    if any(marker in compact for marker in ["比较", "对比", "差异", "选型"]):
        steps.insert(1, "保留所有明确比较对象，避免遗漏关键方案。")
    if any(marker in compact for marker in ["最新", "202", "价格", "政策", "今天", "近期"]):
        steps.insert(-1, "优先检索较新的资料，并标注时效性风险。")
    return steps[:6]


async def plan_research_with_clarification(query: str, context: str) -> ResearchPlanDecision:
    plan = fallback_research_plan(query)
    fallback = _fallback_plan_decision(query, context, plan)
    try:
        decision = await LLM().generate_json(_planner_prompt(query, context, plan), ResearchPlanDecision)
    except Exception:
        return fallback
    return _normalize_plan_decision(decision, query, context, plan, fallback)


def _planner_prompt(query: str, context: str, plan: ResearchPlan) -> str:
    context_block = context[-RESEARCH_CONTEXT_LIMIT:] if context else "无"
    return f"""
你是 Deep Research 的启动规划器，模仿 ChatGPT Deep Research 的启动流程。

目标：
1. 判断用户的研究请求是否足够明确。
2. 如果问题模糊，先提出 1-3 个必要澄清问题，不要开始研究，不要给泛泛计划。
3. 如果信息足够，生成用户可审阅的研究计划，并改写成给研究 Agent 执行的完整任务。

何时需要澄清：
- 用户只说“推荐买什么”“研究一下这个”“继续”等，且当前会话没有足够约束。
- 缺少会显著影响研究方向的约束，例如产品类别、预算、地区、用途、时间范围、比较对象、输出形式。
- 当前问题依赖指代词，但会话上下文无法解析。

何时不需要澄清：
- 当前会话已经提供了明确主题、对象和目标。
- 虽有少量缺省值，但可以把它们写入 assumptions 并继续规划。

计划要求：
- steps 必须是具体研究动作，3-6 条，不要暴露 breadth/depth/mode/token 等内部参数。
- 不要写“确认研究范围”这种空泛步骤，除非具体说明要确认什么对象/约束。
- rewrittenQuery 要包含用户原始目标、会话上下文里相关信息、关键约束、输出要求。

系统内部上限（只用于你理解规划粒度，不要原样展示给用户）：
- breadth={plan.breadth}
- depth={plan.depth}
- mode={plan.mode}

请你自己给出 suggestedBreadth / suggestedDepth / suggestedMode：
- 简单单主题：breadth 2-3, depth 1。
- 普通资料整理或产品/概念研究：breadth 3-4, depth 1-2。
- 多对象比较、选型、近期事实核查：breadth 4-6, depth 2-3。
- 明确要求系统研究、全面报告、复杂多跳证据：breadth 6-8, depth 3-4。
- 不要因为用户第一句话包含“分析”就直接使用最大值。
- suggestedBreadth 不得超过 {get_settings().max_research_breadth}，suggestedDepth 不得超过 {get_settings().max_research_depth}。

当前会话上下文：
{context_block}

用户最新输入：
{query}
""".strip()


def _fallback_plan_decision(query: str, context: str, plan: ResearchPlan) -> ResearchPlanDecision:
    compact = " ".join(query.split())
    if _needs_clarification(compact, context):
        return ResearchPlanDecision(
            needsClarification=True,
            questions=_clarifying_questions(compact),
        )
    return ResearchPlanDecision(
        needsClarification=False,
        questions=[],
        planTitle=title_from_query(compact),
        planSummary=_plan_summary(compact),
        steps=_default_user_plan_steps(compact),
        rewrittenQuery=compose_research_query(query, context),
        assumptions=[],
        suggestedBreadth=plan.breadth,
        suggestedDepth=plan.depth,
        suggestedMode=plan.mode,
    )


def _normalize_plan_decision(
    decision: ResearchPlanDecision,
    query: str,
    context: str,
    plan: ResearchPlan,
    fallback: ResearchPlanDecision,
) -> ResearchPlanDecision:
    if decision.needsClarification:
        questions = [question.strip() for question in decision.questions if question.strip()][:3]
        if not questions:
            questions = fallback.questions or _clarifying_questions(query)
        return ResearchPlanDecision(needsClarification=True, questions=questions)
    steps = [step.strip() for step in decision.steps if step.strip()][:6]
    if len(steps) < 3:
        steps = fallback.steps or _default_user_plan_steps(query)
    title = decision.planTitle.strip() or fallback.planTitle or title_from_query(query)
    summary = decision.planSummary.strip() or fallback.planSummary or _plan_summary(query)
    rewritten = decision.rewrittenQuery.strip() or compose_research_query(query, context)
    return ResearchPlanDecision(
        needsClarification=False,
        questions=[],
        planTitle=title[:80],
        planSummary=summary[:180],
        steps=steps,
        rewrittenQuery=rewritten,
        assumptions=[item.strip() for item in decision.assumptions if item.strip()][:4],
        suggestedBreadth=_clamp_budget(decision.suggestedBreadth, fallback.suggestedBreadth or plan.breadth, "breadth"),
        suggestedDepth=_clamp_budget(decision.suggestedDepth, fallback.suggestedDepth or plan.depth, "depth"),
        suggestedMode=decision.suggestedMode or fallback.suggestedMode or plan.mode,
    )


def research_plan_from_decision(decision: ResearchPlanDecision, query: str) -> ResearchPlan:
    fallback = fallback_research_plan(query)
    breadth = _clamp_budget(decision.suggestedBreadth, fallback.breadth, "breadth")
    depth = _clamp_budget(decision.suggestedDepth, fallback.depth, "depth")
    mode = decision.suggestedMode or fallback.mode
    return ResearchPlan(
        breadth=breadth,
        depth=depth,
        mode=mode,
        rationale="Planner LLM selected research budget; system caps applied.",
    )


def request_research_plan(
    query: str,
    *,
    breadth: int | None = None,
    depth: int | None = None,
    mode: Literal["report", "answer"] | None = None,
) -> ResearchPlan:
    fallback = fallback_research_plan(query)
    return ResearchPlan(
        breadth=_clamp_budget(breadth or 0, fallback.breadth, "breadth"),
        depth=_clamp_budget(depth or 0, fallback.depth, "depth"),
        mode=mode or fallback.mode,
        rationale="Confirmed user-facing research plan; system caps applied.",
    )


def _clamp_budget(value: int | None, fallback: int, kind: str) -> int:
    settings = get_settings()
    maximum = settings.max_research_breadth if kind == "breadth" else settings.max_research_depth
    maximum = max(1, min(maximum, 10 if kind == "breadth" else 6))
    try:
        selected = int(value or fallback)
    except (TypeError, ValueError):
        selected = fallback
    return max(1, min(maximum, selected))


def _needs_clarification(query: str, context: str) -> bool:
    if context and len(context) > 120 and any(marker in query for marker in ["所以", "继续", "哪个", "什么"]):
        return False
    if len(query) <= 8:
        return True
    vague_markers = ["买什么", "推荐", "研究一下", "分析一下", "这个", "哪个好", "怎么办"]
    has_specific_constraint = any(
        marker in query
        for marker in ["预算", "用途", "地区", "时间", "比较", "对比", "型号", "品牌", "论文", "报告", "202"]
    )
    return any(marker in query for marker in vague_markers) and not has_specific_constraint and not context


def _clarifying_questions(query: str) -> list[str]:
    if any(marker in query for marker in ["买", "推荐", "选"]):
        return [
            "你想研究的具体产品类别是什么？",
            "你的预算范围、地区和主要使用场景是什么？",
            "你希望输出偏购买建议、风险清单，还是详细对比报告？",
        ]
    return [
        "这次研究的具体目标是什么？",
        "是否有必须覆盖的对象、时间范围或地区限制？",
        "你希望最终输出成简短结论、对比表，还是完整报告？",
    ]


def _default_user_plan_steps(query: str) -> list[str]:
    steps = [
        "梳理问题中的关键对象、约束和判断标准。",
        "检索权威资料、近期信息和不同立场的证据。",
        "对比证据质量，标注不确定性和可能的反例。",
        "综合结论，给出可执行建议和来源链接。",
    ]
    if any(marker in query for marker in ["比较", "对比", "差异", "选型"]):
        steps.insert(1, "为每个比较对象建立同一套评价维度。")
    if any(marker in query for marker in ["价格", "最新", "今天", "近期", "202"]):
        steps.insert(-1, "优先核对最新价格、时间范围和资料发布时间。")
    return steps[:6]


def _plan_summary(query: str) -> str:
    return f"围绕“{title_from_query(query)}”整理事实、证据、差异和建议。"


def title_from_query(query: str) -> str:
    compact = " ".join(query.split()).strip()
    return compact[:40] or "深度研究"


def compose_chat_prompt(query: str, context: str, memory_context: str = "") -> str:
    parts = []
    if context:
        parts.append("当前会话上下文:\n" + context)
    if memory_context:
        parts.append("显式提供的补充记忆（仅作参考，若与当前会话冲突，以当前会话为准）:\n" + memory_context)
    combined_context = "\n\n".join(parts)
    if combined_context:
        return (
            "你是 Deep Research 应用里的普通回复助手。请结合已有对话直接回答当前问题。"
            "你只能使用当前会话上下文，以及本次 prompt 明确提供的补充记忆。"
            "不要引用其他聊天、其他研究任务或账号级长期记忆，除非它们明确出现在当前会话上下文里。"
            "如果当前会话上下文里包含此前的研究报告、结论或建议，必须优先承接这些内容，"
            "不要声称没有上下文。"
            "补充记忆只能作为背景，不能替代当前会话，也不能当作实时事实。"
            "不要进行网页搜索，不要编造引用；如果需要实时资料，请建议用户切换到深度研究模式。"
            "回答保持清晰、简洁、中文优先。\n\n"
            f"{combined_context}\n\n当前问题: {query}"
        )
    return (
        "你是 Deep Research 应用里的普通回复助手。请直接回答用户问题。"
        "不要进行网页搜索，不要编造引用；如果需要实时资料，请建议用户切换到深度研究模式。"
        "回答保持清晰、简洁、中文优先。\n\n"
        f"当前问题: {query}"
    )


def plan_research(query: str) -> ResearchPlan:
    return fallback_research_plan(query)


def fallback_research_plan(query: str) -> ResearchPlan:
    settings = get_settings()
    max_breadth = max(1, min(settings.max_research_breadth, 10))
    max_depth = max(1, min(settings.max_research_depth, 6))
    compact = query.strip()
    tier = estimate_research_tier(compact)
    breadth_targets = {0: 2, 1: 4, 2: 6, 3: 8}
    depth_targets = {0: 1, 1: 2, 2: 3, 3: 4}
    breadth = min(max_breadth, breadth_targets[tier])
    depth = min(max_depth, depth_targets[tier])
    mode = choose_mode(compact, settings.default_research_mode)
    rationale = (
        f"Manager planned breadth={breadth}, depth={depth}, mode={mode} "
        f"within configured caps breadth<={max_breadth}, depth<={max_depth}."
    )
    return ResearchPlan(breadth=breadth, depth=depth, mode=mode, rationale=rationale)


def estimate_complexity(query: str) -> int:
    return estimate_research_tier(query)


def estimate_research_tier(query: str) -> int:
    compact = query.strip()
    if not compact:
        return 0
    score = 0
    if len(compact) > 120:
        score += 1
    if any(marker in compact for marker in ["系统研究", "全面", "深入", "详细报告", "完整报告"]):
        score += 1
    if any(marker in compact for marker in ["比较", "对比", "差异", "选型", "趋势"]):
        score += 1
    entity_count = _rough_entity_count(compact)
    if entity_count >= 4:
        score += 1
    elif entity_count >= 2 and any(marker in compact for marker in ["比较", "对比", "差异", "选型"]):
        score += 1
    if any(marker in compact for marker in ["证据", "引用", "来源", "生产部署", "合规", "成本"]):
        score += 1
    if any(marker in compact for marker in ["一句话", "简短", "是什么", "定义", "概念"]):
        score -= 1
    return min(score, 3)


def _rough_entity_count(query: str) -> int:
    separators = ["、", " vs ", " VS ", "/", "，", ",", "；", ";"]
    count = 1
    for separator in separators:
        count = max(count, query.count(separator) + 1)
    return count


def choose_mode(query: str, default_mode: str) -> Literal["report", "answer"]:
    if any(marker in query for marker in ["报告", "系统研究", "深入", "全面", "趋势", "选型"]):
        return "report"
    if any(marker in query for marker in ["一句话", "简短", "直接回答", "是什么"]):
        return "answer"
    return "answer" if default_mode == "answer" else "report"
