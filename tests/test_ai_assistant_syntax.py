from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from score_trans.api.ai.routes import router
from score_trans.api.dependencies import get_ai_actions
from score_trans.dao.ai.chat_dao import AiChatDao
from score_trans.dao.settings.settings_dao import SettingsDao
from score_trans.domain.notation.constants import DYNAMICS
from score_trans.domain.notation.jianpu_tokens import DURATION_PREFIXES
from score_trans.domain.notation.mark_catalog import PERFORMANCE_MARKS
from score_trans.exec.ai.actions import AiActions
from score_trans.services.ai.chat_service import AiChatService
from score_trans.services.ai.core.prompts import (
    build_jianpu_assistant_system_prompt,
    build_jianpu_prompt,
)
from score_trans.services.ai.syntax_context import (
    prepare_question,
    reply_validation_note,
)

FIRST_PAGE = (
    'title=曲头🎵\r\n// @page 1 name="PREVIOUS_PAGE_FILE"\r\n'
    '// @part 1 name="右手"\r\n1=Eb\r\n3/4\r\n'
    "h7. | // PREVIOUS_PAGE_CONTENT\r\n"
)
CURRENT_PAGE = (
    '// @page 2 name="CURRENT_PAGE_FILE"\r\n// @part 1 name="右手"\r\n'
    "^xc 1 ^sc 2 \\ppp 4 | // EDITED_PAGE_CONTENT\r\n/L: Do re mi/\r\n"
)
_FENCE = chr(96) * 3


def _fenced(body: str, language: str = "jianpu") -> str:
    return f"{_FENCE}{language}\n{body}\n{_FENCE}"


def _report(prompt: str) -> dict:
    return json.loads(prompt.splitlines()[2])


def test_assistant_grammar_covers_the_registered_vocabulary() -> None:
    prompt = build_jianpu_assistant_system_prompt()
    for mark in PERFORMANCE_MARKS:
        assert re.search(rf"\^{re.escape(mark.token)}(?![\w'])", prompt), mark.token
    for dynamic in DYNAMICS:
        assert re.search(rf"\\{dynamic}(?!\w)", prompt), dynamic
    for prefix, duration in DURATION_PREFIXES.items():
        assert f"{prefix}={duration}" in prompt
    assert "^xc＝二胡：下颤音" in prompt
    assert "^sc＝二胡：上颤音" in prompt
    focused = build_jianpu_assistant_system_prompt(r"解释 ^xc1 和 \ppph3")
    facts = focused.split("【本轮程序查证】")[1]
    assert "^xc＝二胡：下颤音" in facts
    assert r"\ppp＝极弱（pianississimo）" in facts
    assert "^sc" not in facts
    assert "用 {.} 表示带右竖钩结束，{~.} 表示开口结束" in prompt
    assert "2/3$3$" in prompt
    assert "1/3${la}$" in prompt
    assert "普通留空小节单独一行写 |" in prompt
    assert "6/8 的目标为 3 个四分音符" in prompt
    assert r"\mf^.1" in prompt
    structure_facts = build_jianpu_assistant_system_prompt(
        "解释 {.}、{~.}、// @part 和 // @page"
    ).split("【本轮程序查证】")[1]
    for symbol in ("{.}", "{~.}", "// @part", "// @page"):
        assert f"{symbol}＝" in structure_facts
    for compact in (False, True):
        vision_prompt = build_jianpu_prompt(
            target_key="C", title=None, page_index=0, extra_prompt=None, compact=compact
        )
        assert "完整演奏标记目录" not in vision_prompt
        assert "1/3${la}$" in vision_prompt
        assert "普通留空小节单独一行写 |" in vision_prompt
        for example in (
            "^rl 1 2 ^re 3 0 |",
            "^q{2,#3}",
            "^q{1,}",
            "^q{1,,2}",
            r"\mf^.1",
            "{~.}",
            "// @part 1",
            "// @page 1",
        ):
            assert example in vision_prompt
        assert not re.search(r"@\d+/\d+:|\$@\d+:\d+|\$\d+:\d+;", vision_prompt)


def test_prompts_use_tuplets_without_ratio_suffixes() -> None:
    prompts = [build_jianpu_assistant_system_prompt()]
    prompts.extend(
        build_jianpu_prompt(
            target_key="C", title=None, page_index=0, extra_prompt=None, compact=compact
        )
        for compact in (False, True)
    )
    for prompt in prompts:
        assert "q$123456$" in prompt
        assert not re.search(r";\d+:\d+\$", prompt)


def test_chat_checks_current_page_and_validates_complete_replies(
    tmp_path: Path,
) -> None:
    answer = _fenced("1=Eb\n3/4\n^xyz 1 2 4 |")

    class Provider:
        def __init__(self) -> None:
            self.messages = []

        def chat(self, messages, **_kwargs):
            self.messages = messages
            return answer

        def stream_chat(self, messages, **_kwargs):
            self.messages = messages
            yield answer[:10]
            yield answer[10:]

    provider = Provider()
    chat = AiChatService(
        dao=AiChatDao(tmp_path / "chat.db"),
        settings=SettingsDao(tmp_path / "settings.db"),
        provider=provider,
    )
    actions = AiActions(chat=chat)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_ai_actions] = lambda: actions
    with TestClient(app) as client:
        response = client.post(
            "/api/ai/chat/stream",
            json={
                "message": "请检查当前页",
                "jianpu_text": FIRST_PAGE + CURRENT_PAGE,
                "workspace_page_number": 2,
            },
        )
    assert response.status_code == 200
    events = [
        (event.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        for event, data in (
            record.splitlines() for record in response.text.strip().split("\n\n")
        )
    ]
    assert events[-1][0] == "done"
    result = events[-1][1]
    assert (
        "".join(data["content"] for name, data in events if name == "delta")
        == (result["message"]["content"])
    )
    assistant_text = result["message"]["content"]
    assert "尚不可直接使用" in assistant_text
    assert "第 3 行第 1 列" in assistant_text
    assert chat.get_messages(result["session_id"])[-1].content == assistant_text

    assert "^xc＝二胡：下颤音" in provider.messages[0]["content"]
    assert r"\mf^.1" in provider.messages[0]["content"]
    assert (
        "小节线后用 {.} 表示带右竖钩结束，{~.} 表示开口结束"
        in provider.messages[0]["content"]
    )
    attached = provider.messages[-1]["content"]
    report = _report(attached)
    assert report["页首生效调拍"] == "1=Eb，3/4"
    assert report["诊断总数"] == 0
    assert "EDITED_PAGE_CONTENT" in report["简谱"]
    assert r"^xc 1 ^sc 2 \ppp 4 |" in report["简谱"]
    assert "PREVIOUS_PAGE" not in attached


def test_scoped_diagnostics_keep_document_coordinates_and_attachment_boundaries() -> (
    None
):
    selected = CURRENT_PAGE.replace("^sc", "^xyz")
    report = _report(
        prepare_question("检查", FIRST_PAGE.replace("h7.", "^bad h7.") + selected, 2)
    )
    errors = report["诊断"]
    assert [(item["行"], item["小节"]) for item in errors] == [(9, "2")]
    assert "^xyz" in errors[0]["说明"]
    assert "^bad" not in json.dumps(report, ensure_ascii=False)
    missing = _report(prepare_question("检查", FIRST_PAGE + CURRENT_PAGE, 3))
    assert "无法定位" in missing["状态"]
    assert "简谱" not in missing


def test_replies_check_only_complete_score_blocks() -> None:
    valid = _fenced("tempo=120\ntitle=Invention 5\n1=Eb\n4/4\n^xc 1 ^sc 2 \\ppp h3 |")
    invalid = _fenced("^xyz 1 |")
    fragment = _fenced("^sc 2", "jianpu_fragment")
    reply = f"<think>\n{invalid}\n</think>\n{fragment}\n{valid}"
    assert "第 1 段简谱：通过程序" in reply_validation_note(reply)
    assert "第 2 段" not in reply_validation_note(reply)
    assert reply_validation_note(fragment) == ""
    assert "尚不可直接使用" in reply_validation_note(
        "jianpu\n" + _fenced("^xyz 1 |", "")
    )
    assert "通过程序" in reply_validation_note(_fenced("1=C\n4/4\nw1 |", "text"))
    assert reply_validation_note(_fenced("1=C\nhint", "text")) == ""
    assert "存在时值" in reply_validation_note(_fenced("1 |"))
    assert "尚不可直接使用" in reply_validation_note(f"{_FENCE}jianpu\n1=C\n1")
    text = prepare_question("检查\n" + invalid, None, None)
    assert "用户粘贴的简谱块 1 的程序检查结果" in text
    assert "^xyz" in text


def test_replies_ignore_continuation_thinking_inside_a_score_fence() -> None:
    continued = _fenced("1=C\n4/4\n1 2 <think>续写</think>\n\n3 4 |")
    assert "通过程序" in reply_validation_note(continued)
    assert "缺少小节" in reply_validation_note(_fenced("1=C\n4/4"))
    unfinished = f"{_FENCE}jianpu\n1=C\n4/4\n1 <think>续写"
    assert reply_validation_note(unfinished).startswith(f"</think>\n\n\n{_FENCE}")


def test_chord_marker_prompt_rules_parse_and_reach_fresh_chat_session(
    tmp_path: Path,
) -> None:
    from score_trans.domain.parse.jianpu_text import parse_jianpu_score

    vision_normal = build_jianpu_prompt(
        target_key="C", title=None, page_index=0, extra_prompt=None, compact=False
    )
    vision_compact = build_jianpu_prompt(
        target_key="C", title=None, page_index=0, extra_prompt=None, compact=True
    )
    for prompt in (vision_normal, vision_compact):
        assert "【和弦名标记 /C:" in prompt
        assert "/C: h{C} h{Am7} /" in prompt
        assert "/C: h{C/G} h{G7} /" in prompt
        for block, labels in (
            ("/C: h{C} h{Am7} /", ["C", "Am7"]),
            ("/C: h{C/G} h{G7} /", ["C/G", "G7"]),
        ):
            score = parse_jianpu_score(f"1=C\n4/4\nh1 3 4 |\n{block}")
            got = [b.text for b in score.measures[0].text_blocks if b.role == "chord"]
            assert got == labels

    sample = "1=C\n4/4\nh1 3 4 |\n/L: 春 风 来 /\n/C: h{C} h{Am7} /"
    note = reply_validation_note(_fenced(sample))
    assert "通过程序语法、时值和歌词检查" in note

    answer = _fenced(sample)
    captured: list[list[dict]] = []

    class Provider:
        def chat(self, messages, **_kwargs):
            captured.append(messages)
            return answer

        def stream_chat(self, messages, **_kwargs):
            captured.append(messages)
            yield answer

    provider = Provider()
    chat = AiChatService(
        dao=AiChatDao(tmp_path / "chord-chat.db"),
        settings=SettingsDao(tmp_path / "chord-settings.db"),
        provider=provider,
    )
    app = FastAPI()
    app.include_router(router, prefix="/api")
    app.dependency_overrides[get_ai_actions] = lambda: AiActions(chat=chat)
    with TestClient(app) as client:
        response = client.post(
            "/api/ai/chat/stream",
            json={"message": "请给上方标出 C 和 Am7 和弦名", "jianpu_text": sample},
        )
    assert response.status_code == 200
    assert captured and captured[0][0]["role"] == "system"
    system_prompt = captured[0][0]["content"]
    assert "和弦标记：/C:" in system_prompt
    assert "区别于同时发声的柱式和弦音 [1+3+5]" in system_prompt
    # 全新会话无历史消息干扰：messages 只有 system + 本轮 user。
    assert len(captured[0]) == 2 and captured[0][1]["role"] == "user"
