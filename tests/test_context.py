from deep_research.context import ConversationStore


def test_conversation_store_isolates_sessions_and_keeps_recent_context(tmp_path):
    store = ConversationStore(tmp_path / "context.db")

    store.append(user_id=1, session_id="a", role="user", content="第一条")
    store.append(user_id=1, session_id="b", role="user", content="其他会话")
    store.append(user_id=2, session_id="a", role="user", content="其他用户")
    store.append(user_id=1, session_id="a", role="assistant", content="回答")

    context = store.context_text(user_id=1, session_id="a")

    assert "用户: 第一条" in context
    assert "助手: 回答" in context
    assert "其他会话" not in context
    assert "其他用户" not in context


def test_conversation_store_compacts_long_assistant_report(tmp_path):
    store = ConversationStore(tmp_path / "context.db")
    report = "开头" * 2200 + "。最终建议：优先购买保修完整的型号。" + "末尾" * 2200

    store.append(user_id=1, session_id="a", role="assistant", content=report)

    context = store.context_text(user_id=1, session_id="a")

    assert "报告开头" in context
    assert "报告关键片段" in context
    assert "最终建议" in context
    assert "报告末尾" in context


def test_conversation_store_includes_summary_before_recent_messages(tmp_path):
    store = ConversationStore(tmp_path / "context.db")
    store.append(user_id=1, session_id="a", role="user", content="研究二手 iPhone")
    store.update_summary(user_id=1, session_id="a", summary="用户关注二手 iPhone 购买建议。")
    store.append(user_id=1, session_id="a", role="assistant", content="建议关注保修。")

    context = store.context_text(user_id=1, session_id="a")

    assert "会话摘要" in context
    assert "用户关注二手 iPhone 购买建议" in context
    assert "最近消息" in context
    assert "建议关注保修" in context
