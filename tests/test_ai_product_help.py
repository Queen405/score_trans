from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from score_trans.api.ai.routes import router
from score_trans.api.dependencies import get_ai_actions
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.exec.ai.actions import AiActions
from score_trans.services.ai.chat_service import AiChatService
from score_trans.services.ai.core.prompts import (
    build_jianpu_assistant_system_prompt,
    build_jianpu_prompt,
)


@pytest.mark.parametrize(
    ("question", "facts"),
    [
        (
            "你会什么，软件有哪些功能？",
            ("识别", "工作台", "语法", "设置", "新建简谱", "历史版本"),
        ),
        ("识别失败怎么办？", ("技术详情", "源页", "封面", "单页")),
        ("把谱变成黑白以后空心音符变实了", ("白缝", "调低")),
        ("渲染不出来怎么回事？", ("报错小节", "页边距")),
        ("单张保存为图片", ("当前渲染页", "右侧箭头")),
        ("哪些功能不需要密钥？", ("本地 OMR", "外部模型")),
        ("怎么提供报错信息？", ("文字", "不要要求用户上传截图")),
        ("怎么把五线谱转成简谱？", ("本地 OMR", "MusicXML", "校对")),
        ("How do I convert staff notation to Jianpu?", ("按页", "输入")),
        ("How do I change measures per system?", ("谱面排版", "固定 3–8")),
        ("如何修改起始小节号？", ("修改起始小节号", "仅行首", "隐藏")),
        ("怎么改 OCR 文字框？", ("双击", "Enter", "Backspace")),
        ("语法页有什么快捷键？", ("Ctrl+F", "Ctrl+Shift+C", "复制示例")),
        ("识别结果已保存，连续 A4 未生成", ("定位并校正", "重试转写")),
        ("如何从上次后台任务中断恢复？", ("任务", "历史记录")),
        ("工作台助手能自动读取完整日志吗？", ("排查本页报错", "取消附带", "路径")),
        ("No regularly spaced lines found", ("二值化阈值", "调高", "封面", "自动")),
        ("No system found", ("谱表", "大括号", "二值化阈值")),
        ("识别出来空心符头变实心，符杠粘连", ("调低", "白缝")),
        ("二值化默认是200吗", ("局部自适应", "210", "1–254")),
        (
            "Audiveris too low interline value of 7 pixels",
            ("最小长边像素", "自动放大图片"),
        ),
        ("Timeout 120 seconds for step HEADS", ("识别超时", "单步")),
        ("SIGraph.computeContextualGrade", ("内部错误", "Caused by")),
        ("RunTable.afterUnmarshal", ("工程回读", "Caused by")),
        (
            "java.lang.OutOfMemoryError: Java heap space",
            ("OMR 最大并行页数", "最大堆内存"),
        ),
        (
            "NullPointerException at SIGraph.computeContextualGrade",
            ("内部错误", "Caused by"),
        ),
        (
            "无法合并 Audiveris 乐章 xxx.mvt2.mxl，声部数量不一致",
            ("谱表", "大括号", "声部数量不一致"),
        ),
        ("第25小节符号超出页面可用宽度", ("连音组", "每行小节数", "页边距")),
        ("谱面显示不对，哪里能编辑标记", ("应用", "候选", "来源映射")),
        ("怎样从原谱定位到简谱", ("Ctrl", "Command", "来源映射")),
        ("怎样调成C调并保持音高", ("修改调号时自动转调", "1=C")),
        ("超拍和少拍怎么检查", ("弱起", "声线", "检查小节时值")),
        ("为什么试听时没声音", ("静音", "声线")),
        ("我的 PNG 只有一页", ("当前渲染页", "PDF", "右侧箭头")),
        ("How do I export MIDI with quarter tones?", ("微分音", "MusicXML")),
        ("如何恢复以前保存的版本", ("历史记录", "历史版本", "恢复")),
        ("缓存能清理吗，如何换盘", ("缓存管理", "重启", "历史")),
        ("视觉转写报 429", ("服务与模型", "限流", "API 密钥")),
        ("如何离线使用，OCR 会上传图片吗", ("本地", "识别五线谱文字", "外部")),
    ],
)
def test_assistant_has_verified_product_steps(
    question: str, facts: tuple[str, ...]
) -> None:
    prompt = build_jianpu_assistant_system_prompt(question)
    for fact in facts:
        assert fact in prompt, (question, fact)


@pytest.mark.parametrize(
    "message",
    [
        "java.lang.NullPointerException at Sheet.java:429",
        "小节编号 401 和 403 对不上",
        "第429小节要怎样定位",
        "识别失败，文件 score_page_503.png",
    ],
)
def test_line_and_measure_numbers_are_not_http_errors(message: str) -> None:
    assert "【模型请求与网络错误】" not in build_jianpu_assistant_system_prompt(message)


@pytest.mark.parametrize(
    "message",
    [
        "HTTP 429",
        "错误码：401",
        "接口返回403",
        "status_code=503",
        "429",
        "视觉转写报 429",
    ],
)
def test_provider_codes_with_error_context(message: str) -> None:
    assert "【模型请求与网络错误】" in build_jianpu_assistant_system_prompt(message)


def test_help_is_scoped_to_chat_and_keeps_score_syntax() -> None:
    syntax = build_jianpu_assistant_system_prompt("^xc 怎么写")
    assert "【软件使用指南】" in syntax
    assert "【本轮程序查证】" in syntax and "^xc＝二胡：下颤音" in syntax
    assert "OutOfMemoryError" not in syntax
    for compact in (True, False):
        prompt = build_jianpu_prompt(
            target_key="C", title=None, page_index=0, extra_prompt=None, compact=compact
        )
        assert "【软件使用指南】" not in prompt
        assert "二值化阈值" not in prompt


def test_stream_uses_user_question_and_recent_followup_only(tmp_path: Path) -> None:
    calls = []

    class Recorder:
        def stream_chat(self, messages, **kwargs):
            calls.append(messages)
            yield "请核对原图。"

    chat = AiChatService(
        dao=AiChatDao(tmp_path / "conversation.db"),
        settings=SettingsDao(tmp_path / "settings.db"),
        provider=Recorder(),
    )
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_ai_actions] = lambda: AiActions(
        chat=chat, transcriber=object()
    )
    session = chat.create_session()
    with TestClient(app) as client:
        for message in (
            "No regularly spaced lines found",
            "那怎么调？",
            "调高还是调低？",
            "试了还是没用",
            "我想导出 PNG",
            "具体怎么操作？",
        ):
            response = client.post(
                "/api/ai/chat/stream",
                json={
                    "message": message,
                    "session_id": session.id,
                    "jianpu_text": "1 2 3 4 | // OutOfMemoryError PRIVATE_SCORE",
                },
            )
            assert "event: done" in response.text
    assert len(calls) == 6
    for messages in calls:
        assert messages[0]["role"] == "system"
        assert "PRIVATE_SCORE" not in messages[0]["content"]
        assert "OutOfMemoryError" not in messages[0]["content"]
        assert "PRIVATE_SCORE" in messages[-1]["content"]
    assert "No regularly spaced lines found" in calls[0][0]["content"]
    assert "No regularly spaced lines found" in calls[1][0]["content"]
    for messages in calls[2:4]:
        assert "No regularly spaced lines found" in messages[0]["content"]
    for messages in calls[4:]:
        assert "No regularly spaced lines found" not in messages[0]["content"]
        assert "【导出与打印】" in messages[0]["content"]
    assert all(
        "软件使用指南" not in item.content for item in chat.get_messages(session.id)
    )
