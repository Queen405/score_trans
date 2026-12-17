from __future__ import annotations

import json

import pytest

from score_trans.models.ai.schemas import AiMeasureReviewRequest
from score_trans.models.common.errors import AITranscriptionError
from score_trans.services.ai.measure_review import (
    _pitch_candidates,
    review_score_measure,
)
from score_trans.services.ai.providers import _vision
from score_trans.services.ai.providers._http import StreamChunk
from score_trans.services.ai.providers.deepseek import DeepSeekVisionProvider

XML = '<score-partwise><part id="P1"><measure number="1"/><measure number="2"><note/></measure></part></score-partwise>'
DOC = "// @page 1\n1=C 4/4\n1 2 3 4 |\n// @page 2\n1=C 4/4\n1 2 3 4 :|"


def request() -> AiMeasureReviewRequest:
    return AiMeasureReviewRequest(
        original_png="data:image/png;base64,YQ==",
        overlay_png="data:image/png;base64,Yg==",
        document=DOC,
        offsets=[DOC.rindex("1")],
        part_id="P1",
        number="2",
        musicxml_file_id="abc",
    )


@pytest.mark.parametrize("thinking", [True, False])
def test_vision_context(monkeypatch: pytest.MonkeyPatch, thinking: bool) -> None:
    req = request()
    req.thinking = thinking
    sent = {}

    def complete(**kwargs: object) -> list[StreamChunk]:
        sent.update(kwargs)
        return [StreamChunk("<think>reason</think>2 2"), StreamChunk(" 3 4", "stop")]

    monkeypatch.setattr(_vision, "chat_completion_chunks", complete)
    [response] = review_score_measure(req, XML, DeepSeekVisionProvider(api_key="test"))
    assert response.start == DOC.rindex("1")
    assert response.original_text == "1 2 3 4"
    assert response.result == "2 2 3 4"
    assert sent["extra_body"] == (
        {"thinking": {"type": "enabled"}, "reasoning_effort": "medium"}
        if thinking
        else {"thinking": {"type": "disabled"}}
    )
    assert DeepSeekVisionProvider.extra_body["thinking"]["type"] == "enabled"
    assert DeepSeekVisionProvider.extra_body["reasoning_effort"] == "max"
    assert DeepSeekVisionProvider.review_extra_body["reasoning_effort"] == "medium"
    prompt, scan, overlay = sent["messages"][1]["content"]
    assert scan["image_url"]["url"] == req.original_png
    assert overlay["image_url"]["url"] == req.overlay_png
    data = json.loads(prompt["text"].splitlines()[-1])
    assert data["events"][0]["duration"] == "1"
    assert 'number="2"' in data["musicxml"] and 'number="1"' not in data["musicxml"]
    assert data["jianpu"] == response.original_text
    assert "@page" not in data["jianpu"]


@pytest.mark.parametrize(
    "answer",
    ["没问题", "1 2 3 4", "1 2 | 3 4", "说明", "1 2 3 4\n// @page 3", "(1 2 3 4)"],
)
def test_only_measure_content(monkeypatch: pytest.MonkeyPatch, answer: str) -> None:
    provider = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(provider, "review_measure", lambda *_: answer)
    if answer in ("没问题", "1 2 3 4"):
        assert review_score_measure(request(), XML, provider)[0].result == "没问题"
    else:
        with pytest.raises(AITranscriptionError):
            review_score_measure(request(), XML, provider)


def test_no_ambiguous_measure() -> None:
    req = request()
    req.offsets.append(DOC.index("1 2"))
    with pytest.raises(ValueError):
        review_score_measure(req, XML, DeepSeekVisionProvider(api_key="test"))


def test_piano_measure_reviews_both_staves_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    req = request()
    req.document = (
        '// @page 1\n// @part 1 name="Piano (staff 1)"\n1=C\n4/4\n1 2 3 4 | w0 |\n'
        '// @part 2 name="Piano (staff 2)"\n1=C\n4/4\n5 6 7 1 | w0 |'
    )
    req.offsets = [req.document.index("1 2"), req.document.index("5 6")]
    xml = XML.replace(
        "<note/>", "<note><staff>1</staff></note><note><staff>2</staff></note>"
    )
    provider = DeepSeekVisionProvider(api_key="test")
    calls = []

    def answer(prompt: str, images: tuple[str, str], thinking: bool) -> str:
        calls.append(json.loads(prompt.splitlines()[-1]))
        return "2 2 3 4" if len(calls) == 1 else "5 6 7 2"

    monkeypatch.setattr(provider, "review_measure", answer)
    results = review_score_measure(req, xml, provider)
    assert len(calls) == 2
    assert [row["jianpu"] for row in calls] == ["1 2 3 4", "5 6 7 1"]
    assert [item.start for item in results] == req.offsets
    assert [item.result for item in results] == ["2 2 3 4", "5 6 7 2"]
    monkeypatch.setattr(provider, "review_measure", lambda *_: "1 2 3 4 | 1")
    with pytest.raises(AITranscriptionError, match="Invalid measure"):
        review_score_measure(req, xml, provider)
    req.offsets[-1] = req.document.rindex("w0")
    with pytest.raises(ValueError, match="mapping"):
        review_score_measure(req, xml, provider)


def test_review_rechecks_invalid_output_once(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = DeepSeekVisionProvider(api_key="test")
    replies = iter(["1 2 | 3 4", "2 2 3 4"])
    monkeypatch.setattr(provider, "review_measure", lambda *_: next(replies))
    [result] = review_score_measure(request(), XML, provider)
    assert result.result == "2 2 3 4"


def test_review_does_not_apply_partial_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(
        _vision, "chat_completion_chunks", lambda **_: [StreamChunk("1 2", "length")]
    )
    with pytest.raises(ValueError, match="Incomplete vision"):
        review_score_measure(request(), XML, provider)


def test_pitch_candidates_preserve_measure_structure() -> None:
    original = "q1 [3+5] s6, ^> 4"
    candidates = _pitch_candidates(original)

    assert candidates[0].text == original
    assert all(
        candidate.text.count("[") == original.count("[") for candidate in candidates
    )
    assert all("^>" in candidate.text for candidate in candidates)
    assert any(
        candidate.before == "1" and candidate.after == "2" for candidate in candidates
    )
    assert any(
        candidate.before == "6," and candidate.after == "5," for candidate in candidates
    )


def test_candidate_number_applies_one_pitch_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = DeepSeekVisionProvider(api_key="test")
    monkeypatch.setattr(provider, "review_measure", lambda *_: "1")

    [response] = review_score_measure(request(), XML, provider)

    assert response.result == "2 2 3 4"
