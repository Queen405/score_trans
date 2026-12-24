from fractions import Fraction

from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.write.jianpu_text import score_to_jianpu_text
from score_trans.exec.convert.actions import ConvertActions
from score_trans.models.convert.schemas import (
    MusicXmlBatchConvertRequest,
    MusicXmlToJianpuRequest,
)
from score_trans.models.score import (
    DocumentState,
)
from score_trans.models.settings.config import ToolConfig
from score_trans.services.files.upload_service import UploadService


def _page_with_two_parts(*, initial: bool = False, change: bool = False) -> str:
    parts = []
    for part_id, divisions in (("P1", 2), ("P2", 3)):
        measures = []
        for index, duration in enumerate([6, 4] if change else [6], start=1):
            attrs = f"<divisions>{divisions}</divisions>" if initial else ""
            tempo = ""
            if part_id == "P1" and (initial or index == 2):
                numerator, denominator, bpm = (12, 8, 115) if initial else (4, 4, 120)
                attrs += f"<time><beats>{numerator}</beats><beat-type>{denominator}</beat-type></time>"
                tempo = f'<direction><sound tempo="{bpm}"/></direction>'
            measures.append(
                f'<measure number="{index}"><attributes>{attrs}</attributes>{tempo}'
                "<note><pitch><step>C</step><octave>4</octave></pitch>"
                f"<duration>{duration * divisions}</duration></note></measure>"
            )
        parts.append(f'<part id="{part_id}">{"".join(measures)}</part>')
    return f"<score-partwise>{''.join(parts)}</score-partwise>"


def test_musicxml_page_changes_are_shared_at_the_bar_with_independent_divisions() -> (
    None
):
    state = DocumentState()
    musicxml_to_scores(_page_with_two_parts(initial=True), document_state=state)
    scores = musicxml_to_scores(_page_with_two_parts(change=True), document_state=state)
    assert state.divisions_by_part == {"P1": 2, "P2": 3}
    assert (state.beats, state.beat_type, state.tempo) == (4, 4, 120)
    # 拍号按分谱隔离：P1 为 12/8，P2 保持自己的 4/4；速度仍共享。
    assert [(score.beats, score.beat_type, score.tempo) for score in scores] == [
        (12, 8, 115),
        (4, 4, 115),
    ]
    for score, opening_duration in zip(scores, (6, 4), strict=True):
        assert [
            (m.duration, m.events[0].duration, m.tempo) for m in score.measures
        ] == [
            (opening_duration, 6, 115),
            (4, 4, 120),
        ]


def test_ordered_conversion_keeps_explicit_120_and_lets_manual_tempo_continue(
    tmp_path,
) -> None:
    actions = ConvertActions(uploads=UploadService(ToolConfig(work_dir=tmp_path)))
    start = _page_with_two_parts(initial=True)
    subsequent = _page_with_two_parts(change=True)
    manual_text = "1=C\n12/8\ntempo=105\nw0 |"
    response = actions.musicxml_batch_to_jianpu(
        MusicXmlBatchConvertRequest(
            pages=[
                {
                    "page_id": "manual",
                    "kind": "text",
                    "jianpu_text": manual_text,
                    "working_musicxml": start,
                },
                {
                    "page_id": "continuation",
                    "kind": "musicxml",
                    "working_musicxml": subsequent,
                },
                {"page_id": "skipped", "kind": "gap"},
                {
                    "page_id": "after-gap",
                    "kind": "musicxml",
                    "working_musicxml": subsequent,
                },
            ]
        )
    )
    continuation, after_gap = response.pages
    assert continuation.page_id == "continuation"
    assert continuation.jianpu_text.count("tempo=") == 1
    assert "tempo=120" in continuation.jianpu_text
    assert "tempo=105" not in continuation.jianpu_text
    state = DocumentState()
    parse_jianpu_parts(manual_text, _document_state=state)
    lead = parse_jianpu_parts(continuation.jianpu_text, _document_state=state)[0].score
    assert [(m.duration, m.tempo) for m in lead.measures] == [(6, 105), (4, 120)]
    assert parse_jianpu_parts(after_gap.jianpu_text)[0].score.measures[0].tempo == 120


def test_ordered_preserve_conversion_reserves_voice_rows_across_pages(tmp_path) -> None:
    actions = ConvertActions(uploads=UploadService(ToolConfig(work_dir=tmp_path)))
    first = _page_with_two_parts(initial=True)
    second = _page_with_two_parts().replace(
        "</measure>",
        """<backup><duration>12</duration></backup>
           <forward><duration>3</duration></forward>
           <note id="st__n-s2-i20"><pitch><step>E</step><octave>4</octave></pitch>
           <duration>9</duration><voice>2</voice></note></measure>""",
        1,
    )
    converted = actions.musicxml_batch_to_jianpu(
        MusicXmlBatchConvertRequest(
            polyphony_mode="preserve",
            pages=[
                {"page_id": "1", "kind": "musicxml", "working_musicxml": first},
                {"page_id": "2", "kind": "musicxml", "working_musicxml": second},
            ],
        )
    )
    opening, continuation = [
        [part.score for part in parse_jianpu_parts(page.jianpu_text)]
        for page in converted.pages
    ]
    assert [s.part_name for s in opening] == [s.part_name for s in continuation]
    assert len(opening) == len(continuation) == 3
    assert [event.duration for event in opening[1].measures[0].events] == [
        Fraction(3, 2)
    ] * 4
    event = next(e for e in continuation[1].measures[0].events if e.kind == "note")
    assert (event.start, event.duration) == (Fraction(3, 2), Fraction(9, 2))
    text = converted.pages[1].jianpu_text.encode("utf-16-le")
    assert any(
        anchor.source_id == "s2:i20"
        and text[2 * anchor.start_utf16 : 2 * anchor.end_utf16].decode("utf-16-le")
        == "3"
        for anchor in converted.pages[1].text_anchors
    )


def test_ordered_preserve_conversion_fills_a_staff_omitted_on_one_page(
    tmp_path,
) -> None:
    actions = ConvertActions(uploads=UploadService(ToolConfig(work_dir=tmp_path)))
    upper = """<note><pitch><step>C</step><octave>4</octave></pitch><duration>4</duration>
      <voice>1</voice><staff>1</staff></note><backup><duration>4</duration></backup>"""
    lower = """<note><pitch><step>E</step><octave>3</octave></pitch><duration>4</duration>
      <voice>5</voice><staff>2</staff></note>"""
    request = MusicXmlBatchConvertRequest(
        polyphony_mode="preserve",
        pages=[
            {
                "page_id": str(index),
                "kind": "musicxml",
                "working_musicxml": (
                    '<score-partwise><part id="P1"><measure number="1">'
                    f"<attributes><divisions>1</divisions></attributes>{notes}"
                    "</measure></part></score-partwise>"
                ),
            }
            for index, notes in enumerate((lower, upper + lower))
        ],
    )

    result = actions.musicxml_batch_to_jianpu(request)
    first, second = [
        [part.score for part in parse_jianpu_parts(page.jianpu_text)]
        for page in result.pages
    ]
    assert [len(first), len(second)] == [2, 2]
    upper_rests = first[0].measures[0].events
    assert len(upper_rests) == 4
    assert all(event.kind == "rest" and not event.hidden for event in upper_rests)
    assert [
        scores[1].measures[0].events[0].pitches[0].degree for scores in (first, second)
    ] == [3, 3]
    assert second[0].measures[0].events[0].pitches[0].degree == 1


def test_batch_conversion_carries_ocr_title_and_opening_tempo(tmp_path) -> None:
    actions = ConvertActions(uploads=UploadService(ToolConfig(work_dir=tmp_path)))
    attachments = [
        {
            "id": "title",
            "text": "原谱标题",
            "role": "title",
            "anchor": {"kind": "score_start"},
        },
        {
            "id": "opening",
            "text": "𝅘𝅥＝８４",
            "role": "expression",
            "anchor": {"kind": "score_start"},
        },
        {
            "id": "later",
            "text": "♩=60",
            "role": "expression",
            "anchor": {"kind": "source_relative", "relative_y": 0.8},
        },
    ]
    xml = _page_with_two_parts()
    response = actions.musicxml_batch_to_jianpu(
        MusicXmlBatchConvertRequest(
            pages=[
                {
                    "page_id": "1",
                    "kind": "musicxml",
                    "working_musicxml": xml,
                    "text_attachments": attachments,
                },
                {"page_id": "2", "kind": "musicxml", "working_musicxml": xml},
                {
                    "page_id": "3",
                    "kind": "musicxml",
                    "working_musicxml": _page_with_two_parts(initial=True),
                    "text_attachments": attachments,
                },
            ]
        )
    )

    opening, continuation, native = response.pages
    assert "title=原谱标题\n" in opening.jianpu_text
    assert opening.jianpu_text.count("tempo=84") == 1
    assert "tempo=60" not in opening.jianpu_text
    assert "tempo=" not in continuation.jianpu_text
    assert "tempo=115" in native.jianpu_text
    assert "tempo=84" not in native.jianpu_text
    state = DocumentState()
    parse_jianpu_parts(opening.jianpu_text, _document_state=state)
    assert all(
        part.score.measures[0].tempo == 84
        for part in parse_jianpu_parts(continuation.jianpu_text, _document_state=state)
    )


def test_resetting_a_page_after_a_gap_writes_the_new_default_tempo(tmp_path) -> None:
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    path = tmp_path / "continuation.musicxml"
    path.write_text(_page_with_two_parts(), encoding="utf-8")
    request = MusicXmlToJianpuRequest(
        musicxml_file_id=uploads.register(path),
        preceding_pages=[
            {"page_id": "1", "kind": "text", "jianpu_text": "tempo=115\n12/8\nw0 |"},
            {"page_id": "2", "kind": "gap"},
        ],
    )
    result = ConvertActions(uploads=uploads).musicxml_to_jianpu_response(request)
    assert result.jianpu_text.count("tempo=120") == 1
    state = DocumentState(tempo=115, tempo_explicit=True)
    assert all(
        part.score.measures[0].tempo == 120
        for part in parse_jianpu_parts(result.jianpu_text, _document_state=state)
    )


def test_writer_replaces_pitchless_note_with_parseable_rest() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><duration>1</duration></note>
      </measure></part>
    </score-partwise>
    """

    text = score_to_jianpu_text(musicxml_to_scores(xml)[0])

    assert "?" not in text
    assert "0" in text
    assert parse_jianpu_score(text).measures


def test_writer_drops_nonstandard_dynamic_instead_of_emitting_invalid_token() -> None:
    xml = """
    <score-partwise version="4.0">
      <part-list><score-part id="P1"><part-name>Music</part-name></score-part></part-list>
      <part id="P1"><measure number="1">
        <attributes>
          <divisions>1</divisions><key><fifths>0</fifths></key>
          <time><beats>4</beats><beat-type>4</beat-type></time>
        </attributes>
        <note><pitch><step>C</step><octave>4</octave></pitch><duration>1</duration>
          <notations><dynamics><other-dynamics>molto</other-dynamics></dynamics></notations>
        </note>
      </measure></part>
    </score-partwise>
    """

    text = score_to_jianpu_text(musicxml_to_scores(xml)[0])

    assert "\\molto" not in text
    assert parse_jianpu_score(text).measures
