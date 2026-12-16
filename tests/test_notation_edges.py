from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import mido
import pytest
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts, parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.playback.playback_timeline import score_parts
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.models.score import JianpuScore
from score_trans.services.export.export_service import ExportService


def _midi(scores: list[JianpuScore], path: Path) -> list[tuple[int, int, int]]:
    ExportService().export_midi_scores(scores, path)
    return [
        (m.note, m.velocity, m.time)
        for t in mido.MidiFile(path).tracks
        for m in t
        if m.type in ("note_on", "note_off")
    ]


@pytest.mark.parametrize("mode", ["auto", "preserve"])
@pytest.mark.parametrize("begin,end", [(1, 3), (0, 2), (1, 2), (0, 3), (1, 5)])
def test_tuplet_octaves_do_not_change_midi(
    tmp_path: Path, mode: str, begin: int, end: int
) -> None:
    root = ET.fromstring(jianpu_to_musicxml("$123$ 4 5 6 |"))
    m = root.find(".//measure")
    assert m is not None
    for index, action in [(end, "stop"), (begin, "down")]:
        m.insert(
            list(m).index(m.findall("note")[index]),
            ET.fromstring(
                f'<direction><direction-type><octave-shift type="{action}" size="8"/></direction-type></direction>'
            ),
        )
    original = musicxml_to_scores(ET.tostring(root, encoding="unicode"), target_key="C")
    before = _midi(original, tmp_path / "before.mid")
    text = scores_to_jianpu_document(original, polyphony_mode=mode).text
    assert _midi(parse_jianpu_scores(text), tmp_path / "after.mid") == before
    assert not validate_jianpu_document(text)[0]
    if (begin, end) == (0, 3):
        assert chr(92) + "8+" in text


def _page(number: int, groups: list[int | None]) -> str:
    lines = [f"// @page {number}"]
    for i, g in enumerate(groups):
        suffix = "" if g is None else f" group={g}"
        lines.extend(
            [
                f'// @part {i + 1} name="Piano (staff {i % 2 + 1})"{suffix}',
                f"{i + 1} 2 3 4 |",
            ]
        )
    return "\n".join(lines) + "\n"


def test_second_piano_can_be_only_instrument_on_page() -> None:
    text = _page(1, [1, 1, 2, 2]) + _page(2, [2, 2])
    rows = parse_jianpu_scores(text)
    assert [track[1].measures[0].absent_part for track in score_parts(rows)] == [
        True,
        True,
        False,
        False,
    ]
    rewritten = scores_to_jianpu_document(rows).text
    again = score_parts(parse_jianpu_scores(rewritten))
    assert [track[1].measures[0].absent_part for track in again] == [
        True,
        True,
        False,
        False,
    ]


def test_order_cycle_points_to_second_page() -> None:
    def page(n: int, names: str) -> str:
        return f"// @page {n}\n" + "".join(
            f'// @part {i} name="{name}" group=1\n1 |\n'
            for i, name in enumerate(names, 1)
        )

    src = page(1, "AB") + page(2, "BA")
    issue = validate_jianpu_document(src)[0][0]
    assert "顺序" in str(issue.message) and issue.line > 5


@pytest.mark.parametrize("gap", ["0", "q0", "1/3$0$"])
def test_trailing_lyric_gap_overflow(gap: str) -> None:
    text = f"1 2 3 4 |\n/L: w春 {gap}/"
    errors, lyrics, _ = validate_jianpu_document(text)
    assert len(errors) == 1 and text[errors[0].start : errors[0].end] == gap
    assert lyrics[0].words == 1
    with pytest.raises(ValueError, match="歌词"):
        jianpu_to_musicxml(text)
    assert (
        len(parse_jianpu_parts(text, recover=True)[0].score.measures[0].text_blocks)
        == 1
    )


def test_automatic_and_explicit_groups_can_coexist() -> None:
    scores = parse_jianpu_scores(_page(1, [1, 1, None, None]))
    for i, score in enumerate(scores):
        score.musicxml_part_id = "P1" if i < 2 else "P2"
    doc = scores_to_jianpu_document(scores)
    assert [s.part_group for s in parse_jianpu_scores(doc.text)] == [1, 1, 2, 2]


def test_live_stops_when_target_closes(monkeypatch: pytest.MonkeyPatch) -> None:
    from score_trans.domain.parse.preview import live_jianpu

    source = "".join(
        f'// @page {n}\n// @part 1 name="A"\n{body}\n'
        for n, body in enumerate(
            [r"\8+ 1 2 3 4 |", r"5 6 \8! 7 1 |"] + ["1 2 3 4 |"] * 40, 1
        )
    )
    count = 0
    read = live_jianpu._parse_live_segment

    def counted(*args, **kwargs):
        nonlocal count
        count += 1
        return read(*args, **kwargs)

    monkeypatch.setattr(live_jianpu, "_parse_live_segment", counted)
    live = live_jianpu.select_live_measure(source, source.index("1 2"))
    assert live.score.measures[0].ranges[0].finish < 1
    assert count == 2


def test_group_recovery_keeps_other_parts_and_marks_bad_attribute() -> None:
    from score_trans.domain.parse.preview.live_jianpu import select_live_measure

    src = _page(1, [1, 1, 3, 3]).replace("group=3", "group=", 1)
    err = validate_jianpu_document(src)[0][0]
    assert err.line == 6 and err.end > err.start
    parts = parse_jianpu_parts(src, recover=True)
    assert parts[2].score.measures[0].syntax_error
    assert all(parts[i].score.measures[0].events for i in (0, 1, 3))
    live = select_live_measure(src, src.index("3 2 3 4"))
    assert live.warnings and live.warnings[0].line == 6


def test_no_available_id_keeps_manual_numbers_and_default_names() -> None:
    src = _page(1, [1, 1, None, None, 2, 2])
    ss = parse_jianpu_scores(src)
    for i, s in enumerate(ss):
        s.musicxml_part_id = f"P{i // 2}"
    text = scores_to_jianpu_document(ss).text
    assert [s.part_group for s in parse_jianpu_scores(text)] == [1, 1, None, None, 2, 2]


def test_repeated_group_without_ids_does_not_collapse_separate_pianos() -> None:
    src = _page(1, [1, 1, 2, 2]) + _page(2, [1, 1, 2, 2])
    text = scores_to_jianpu_document(parse_jianpu_scores(src)).text
    assert text.count("group=") == 4
    assert [s.part_group for s in parse_jianpu_scores(text)] == [1, 1, 2, 2] * 2


def test_guide_preview_respects_manual_part_bracket() -> None:
    from score_trans.services.render.main import render_jianpu_svg

    text = '// @part 1 name="右手" group=1\n1 2 3 4 |\n// @part 2 name="左手" group=1\n1, 2, 3, 4, |'
    svg = render_jianpu_svg(text)
    assert 'class="system-bracket group-brace"' in svg
    assert 'aria-label="右手"' in svg and 'aria-label="左手"' in svg


def test_partial_page_before_complete_piano_groups() -> None:
    text = _page(1, [2, 2]) + _page(2, [1, 1, 2, 2])
    rewritten = scores_to_jianpu_document(parse_jianpu_scores(text)).text
    assert [s.part_group for s in parse_jianpu_scores(rewritten)] == [2, 2, 1, 1, 2, 2]


def test_adjacent_tuplets_do_not_create_empty_octave_across_barline(
    tmp_path: Path,
) -> None:
    root = ET.fromstring(jianpu_to_musicxml("1 2 3 $456$ | $123$ 4 5 6 |"))
    for m, index, action in zip(
        root.findall(".//measure"), [4, 2], ["down", "stop"], strict=True
    ):
        m.insert(
            list(m).index(m.findall("note")[index]),
            ET.fromstring(
                f'<direction><direction-type><octave-shift type="{action}" size="8"/></direction-type></direction>'
            ),
        )
    scores = musicxml_to_scores(ET.tostring(root, encoding="unicode"), target_key="C")
    before = _midi(scores, tmp_path / "before.mid")
    text = scores_to_jianpu_document(scores).text
    assert not validate_jianpu_document(text)[0], text
    assert _midi(parse_jianpu_scores(text), tmp_path / "after.mid") == before


def test_automatic_groups_follow_partial_pages_with_no_complete_page() -> None:
    pages = []
    for number, instruments in enumerate(("AC", "BC"), 1):
        page = _page(number, [None] * 4)
        for instrument in instruments:
            page = page.replace("Piano", instrument, 2)
        pages.append(page)
    scores = parse_jianpu_scores("".join(pages))
    for score in scores:
        score.musicxml_part_id = score.part_name
    text = scores_to_jianpu_document(scores).text
    assert not validate_jianpu_document(text)[0], text
    assert [s.part_group for s in parse_jianpu_scores(text)] == [1, 1, 3, 3, 2, 2, 3, 3]


def test_incomplete_later_header_keeps_preview_groups() -> None:
    from score_trans.domain.parse.preview.live_jianpu import select_live_measure

    source = _page(1, [1, 1]) + '// @part 3 name="'
    result = select_live_measure(source, source.index("1 2 3 4"))
    assert result.score.part_group == 1


def test_preview_group_warning_after_unfinished_part_uses_source_line() -> None:
    from score_trans.domain.parse.preview.live_jianpu import select_live_measure

    source = '// @part 1 name="A" group=2\n1 |\n// @part 2 name="\n2 |\n// @part 3 name="C" group=1\n3 |'
    result = select_live_measure(source, source.index("3 |"))
    assert result.warnings[0].line == 5
    assert source[result.warnings[0].start : result.warnings[0].end] == "1"
