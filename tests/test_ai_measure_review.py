from __future__ import annotations

import pytest

from score_trans.models.ai.schemas import AiMeasureReviewRequest, ReviewHead
from score_trans.services.ai.measure_review import review_score_measure
from score_trans.services.ai.providers import _vision
from score_trans.services.ai.providers._http import StreamChunk
from score_trans.services.ai.providers.deepseek import DeepSeekVisionProvider

XML = """<score-partwise><part id="P1"><measure number="1">
<attributes><clef><sign>G</sign><line>2</line></clef></attributes>
</measure><measure number="2"><note/></measure><measure number="3"/></part></score-partwise>"""


def request(body: str = "1 2 3 h4") -> AiMeasureReviewRequest:
    doc = "// @page 1\n1=C 4/4\n1 2 3 4 |\n// @page 2\n1=C 4/4\n" + body + " :|"
    return AiMeasureReviewRequest(
        original_png="data:image/png;base64,YQ==",
        heads=[],
        document=doc,
        offsets=[doc.rindex(body)],
        part_id="P1",
        number="2",
        musicxml_file_id="abc",
    )


@pytest.mark.parametrize("effort", ["low", "high", "max"])
@pytest.mark.parametrize("thinking", [True, False])
def test_measure_context(
    monkeypatch: pytest.MonkeyPatch, thinking: bool, effort: str
) -> None:
    req = request()
    req.thinking = thinking
    req.effort = effort
    req.heads = [ReviewHead(x=10, y=42, height=8)]
    sent = {}

    def complete(**kwargs: object) -> list[StreamChunk]:
        sent.update(kwargs)
        return [StreamChunk("<think>reason</think>1 2"), StreamChunk(" 3 4", "stop")]

    monkeypatch.setattr(_vision, "chat_completion_chunks", complete)
    [row] = review_score_measure(req, XML, DeepSeekVisionProvider(api_key="test"))
    assert row.start == req.offsets[0]
    assert (row.status, row.original_text, row.result) == (
        "suggestion",
        "1 2 3 h4",
        "1 2 3 4",
    )
    assert sent["extra_body"] == (
        {"thinking": {"type": "enabled"}, "reasoning_effort": effort}
        if thinking
        else {"thinking": {"type": "disabled"}}
    )
    assert DeepSeekVisionProvider.extra_body["thinking"]["type"] == "enabled"
    assert DeepSeekVisionProvider.extra_body["reasoning_effort"] == "max"
    [message] = sent["messages"]
    scan, prompt = message["content"]
    assert scan["image_url"]["url"] == req.original_png
    manual, task = prompt["text"].split("# 本次校对")
    assert "演奏记号索引" in manual and "示范四" in manual
    assert "q$123$" in manual and "拍号守恒" in manual
    assert "4/4" in task and "1=C" in task and "G谱号第2线" in task
    assert "距图顶约42至42像素" in task
    assert row.original_text in task and "{{" not in task
    assert "1 2 3 4 |" not in task
    for secret in ["@page", "events", "musicxml", "<note"]:
        assert secret not in task


@pytest.mark.parametrize(
    "raw",
    [
        "1 2 | 3 4",
        "说明",
        "4 4 4 4\n// @page 3",
        "(4 4 4 4)",
        "4 4 4 8",
        "4 4 4 r4",
        "8 8 4 2",
        "?",
    ],
)
def test_model_output_is_not_filtered(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    p = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(p, "review_measure", lambda *_: (raw, True))
    [row] = review_score_measure(request(), XML, p)
    assert row.result == raw and row.status == "suggestion"


def test_no_issue_phrase_is_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    p = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(p, "review_measure", lambda *_: ("没问题", True))
    [row] = review_score_measure(request(), XML, p)
    assert row.status == "clean" and row.result == row.original_text


def test_no_ambiguous_measure() -> None:
    req = request()
    req.offsets.append(req.document.index("1 2"))
    with pytest.raises(ValueError):
        review_score_measure(req, XML, DeepSeekVisionProvider(api_key="test"))


def test_piano_measure_reviews_both_staves_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    req = request()
    req.document = '// @page 1\n// @part 1 name="Piano (staff 1)"\n1=C\n4/4\n1 2 3 h4 | w0 |\n// @part 2 name="Piano (staff 2)"\n1=C\n4/4\n5 6 7 h1 | w0 |'
    req.offsets = [req.document.index("1 2"), req.document.index("5 6")]
    xml = XML.replace(
        "<note/>", "<note><staff>1</staff></note><note><staff>2</staff></note>"
    )
    p = DeepSeekVisionProvider(api_key="test")
    calls = []

    def answer(
        prompt: str, image: str, thinking: bool, effort: str
    ) -> tuple[str, bool]:
        calls.append(prompt)
        return ("1 2 3 4" if "第1个" in prompt else "5 6 7 1"), True

    monkeypatch.setattr(p, "review_measure", answer)
    rows = review_score_measure(req, xml, p)
    assert len(calls) == 2 and "第1个" in calls[0] and "第2个" in calls[1]
    assert [r.start for r in rows] == req.offsets
    assert [r.result for r in rows] == ["1 2 3 4", "5 6 7 1"]
    req.offsets[-1] = req.document.rindex("w0")
    with pytest.raises(ValueError, match="mapping"):
        review_score_measure(req, xml, p)


def test_incomplete_stream_is_actionable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        _vision,
        "chat_completion_chunks",
        lambda **_: [StreamChunk("4 4 4 4", "length")],
    )
    [row] = review_score_measure(request(), XML, DeepSeekVisionProvider(api_key="test"))
    assert row.status == "incomplete" and row.result == "4 4 4 4"


@pytest.mark.parametrize(
    ("body", "answer", "number"),
    [
        ("1 2 3 4", "2 3 4 5", "2"),
        ("q0 h1 3 q5 q3", "h1 3 q5 q3", "2"),
        ("1 2", "1 q2", "1"),
        ("q0 h1 3 q5 q3~", "h1 3 q5 q3~", "3"),
        ("7' ^- 6, 5", "6, 5", "1"),
        ("h1 h2 & w3", "h2 h3 & h4 h5", "2"),
        ("3 #4 5 6", "[3+5] #4 5 6", "2"),
        ("1 2 3 4", "OK", "2"),
        ("1 2 3 4", "1 2 3 4", "2"),
        ("1 2 3 4", "1 2", "2"),
    ],
)
def test_all_measures_reach_model(
    monkeypatch: pytest.MonkeyPatch, body: str, answer: str, number: str
) -> None:
    req = request(body)
    req.number = number
    p = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(p, "review_measure", lambda *_: (answer, True))
    [row] = review_score_measure(req, XML.replace(">G<", ">F<"), p)
    assert row.result == (body if answer == "OK" else answer)
    assert row.status == ("clean" if answer in (body, "OK") else "suggestion")


def test_unlabelled_piano_staves_use_document_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    req = request()
    req.document = '// @part 1 name="Piano"\n1=C 4/4\n1 2 3 h4 |\n// @part 2 name="Piano"\n1=C 4/4\n5 6 7 h1 |'
    req.offsets = [req.document.index("1 2"), req.document.index("5 6")]
    xml = XML.replace("<clef>", "<staves>2</staves><clef>")
    p = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(
        p,
        "review_measure",
        lambda prompt, *_: ("1 2 3 4" if "第1个" in prompt else "OK", True),
    )
    rows = review_score_measure(req, xml, p)
    assert [r.status for r in rows] == ["suggestion", "clean"]
    req.offsets = req.offsets[1:]
    assert review_score_measure(req, xml, p)[0].status == "clean"


@pytest.mark.parametrize(
    ("meter", "body", "answer"),
    [
        ("2/4", "1 h2", "1 2"),
        ("3/4", "1 2 q3", "1 2 3"),
        ("6/8", "1. 2", "1. 2."),
        ("3/8", "q1 q2 0", "q1 q2 q0"),
        ("5/4", "h1 h2 h3", "h1 h2 3"),
        ("2/4", "1 h2", "1 q2"),
    ],
)
def test_meter_conservation(
    monkeypatch: pytest.MonkeyPatch,
    meter: str,
    body: str,
    answer: str,
) -> None:
    req = request(body)
    req.document = req.document.replace(
        "1=C 4/4\n" + body, "1=C " + meter + "\n" + body
    )
    p = DeepSeekVisionProvider(api_key="test")
    prompts = []

    def respond(prompt: str, *args: object) -> tuple[str, bool]:
        prompts.append(prompt)
        return answer, True

    monkeypatch.setattr(p, "review_measure", respond)
    [row] = review_score_measure(req, XML, p)
    assert len(prompts) == 1 and meter in prompts[0] and "拍号守恒" in prompts[0]
    assert row.status == "suggestion" and row.result == answer


def test_marks_survive_rhythm_correction(monkeypatch: pytest.MonkeyPatch) -> None:
    p = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(p, "review_measure", lambda *_: (prefix + "q5' q0 0", True))
    prefix = r"\p (s5' s6') s5' ^. s3' (s5' s6') ^. s5' s3' ^- "
    [row] = review_score_measure(request(prefix + "5' q0 0"), XML, p)
    assert row.status == "suggestion"
    assert row.result == prefix + "q5' q0 0"


def test_separate_voices_are_not_sequential_notes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    xml = XML.replace(
        "<note/>", "<note><voice>1</voice></note><backup/><note><voice>2</voice></note>"
    )
    p = DeepSeekVisionProvider(api_key="test")
    answer = "5,. q5, 5, 5, & 6,,. q7,, 1, 5,,"
    monkeypatch.setattr(p, "review_measure", lambda *_: (answer, True))
    [row] = review_score_measure(request("q5, ^- 5, 5, q7,, 1, 5,,"), xml, p)
    assert row.status == "suggestion" and row.result == answer
