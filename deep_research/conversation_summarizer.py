from __future__ import annotations

import logging

from .context import ConversationStore, ConversationTurn
from .llm import LLM

logger = logging.getLogger(__name__)

SUMMARY_TRIGGER_TURNS = 8
SUMMARY_EVERY_TURNS = 4
SUMMARY_RECENT_LIMIT = 20


async def maybe_update_session_summary(
    store: ConversationStore,
    *,
    user_id: int,
    session_id: str,
    force: bool = False,
) -> None:
    count = store.message_count(user_id=user_id, session_id=session_id)
    if count == 0:
        return
    if not force and (count < SUMMARY_TRIGGER_TURNS or count % SUMMARY_EVERY_TURNS != 0):
        return

    previous_summary = store.get_summary(user_id=user_id, session_id=session_id)
    turns = store.recent(user_id=user_id, session_id=session_id, limit=SUMMARY_RECENT_LIMIT)
    prompt = _summary_prompt(previous_summary, turns)
    try:
        summary = await LLM().generate_text(prompt)
    except Exception:
        logger.exception("Failed to update conversation summary")
        return
    store.update_summary(user_id=user_id, session_id=session_id, summary=summary)


def _summary_prompt(previous_summary: str, turns: list[ConversationTurn]) -> str:
    transcript = "\n".join(
        f"{'用户' if turn.role == 'user' else '助手'}: {turn.content[:4000]}"
        for turn in turns
    )
    previous = previous_summary or "无"
    return (
        "请更新一份用于后续对话续写的会话摘要。要求：\n"
        "- 保留用户目标、约束、偏好、已经给出的结论、待解决问题。\n"
        "- 保留具体产品/技术名、数字、推荐结论和重要风险。\n"
        "- 删除寒暄、重复内容、临时错误信息。\n"
        "- 如果新消息修正了旧结论，以新消息为准。\n"
        "- 输出中文，使用 6-10 条短项目符号，总长度不超过 900 字。\n\n"
        f"旧摘要:\n{previous}\n\n"
        f"最近对话:\n{transcript}\n\n"
        "更新后的会话摘要："
    )
