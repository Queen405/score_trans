from __future__ import annotations

import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

import mido
from score_trans.domain.notation.endings import ending_spans
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts, parse_jianpu_scores
from score_trans.domain.playback.playback_timeline import (
    event_onsets,
    playback_visits,
    score_parts,
)
from score_trans.exec.render.actions import RenderActions
from score_trans.models.render.schemas import BatchRenderPageRequest, BatchRenderRequest
from score_trans.models.settings.config import ToolConfig
from score_trans.services.export.export_service import ExportService
from score_trans.services.export.midi_timeline import merge_scores_by_part
from score_trans.services.files.upload_service import UploadService


def test_bach_batch_svg_onsets_match_midi_on_every_page(tmp_path: Path) -> None:
    text = (Path(__file__).parent / "fixtures/bach_playback_pages.jianpu").read_text(
        encoding="utf-8"
    )
    scores = parse_jianpu_scores(text)
    counts = [len(s.measures) for s in scores]
    uploads = UploadService(ToolConfig(work_dir=tmp_path))
    bodies = [
        "".join(body.splitlines(keepends=True)[1:])
        for body in text.split("// @page ")[1:]
    ]
    result = RenderActions(uploads=uploads).render_batch_a4(
        BatchRenderRequest(
            pages=[
                BatchRenderPageRequest(jianpu_text=body, source_page_index=i)
                for i, body in enumerate(bodies)
            ],
        )
    )
    midi_path = tmp_path / "bach.mid"
    ExportService().export_midi_scores(scores, midi_path)
    assert [len(s.measures) for s in scores] == counts, "MIDI export mutated the score"
    midi = mido.MidiFile(midi_path)
    track_starts = []
    for track in midi.tracks:
        tick = 0
        starts = []
        for message in track:
            tick += message.time
            if message.type == "note_on" and message.velocity:
                starts.append(tick)
        track_starts.append(starts)
    tied_continuations: set[tuple[int, int]] = set()
    rendered_scores = merge_scores_by_part(scores)
    measure_count = max(len(score.measures) for score in rendered_scores)
    cells = [
        [
            score.measures[index] if index < len(score.measures) else None
            for score in rendered_scores
        ]
        for index in range(measure_count)
    ]
    for visit in playback_visits(cells):
        for part, measure in enumerate(cells[visit.source_index]):
            if measure is None:
                continue
            for onset, event in event_onsets(measure):
                if event.tie_stop:
                    tied_continuations.add(
                        (
                            round(
                                (visit.performance_start + onset) * midi.ticks_per_beat
                            ),
                            part,
                        )
                    )

    svg_starts = []
    page_ranges = []
    for page in result.pages:
        root = ET.parse(uploads.get_path(page.svg_file_id)).getroot()
        assert root.get("data-playback-version") == "1"
        start, end = page.playback_start_tick, page.playback_end_tick
        assert start is not None and end is not None and start < end
        page_ranges.append((start, end))
        for node in root.iter():
            if "playback-note" not in node.get("class", "").split():
                continue
            tick = int(node.attrib["data-playback-tick"])
            part = int(node.attrib["data-part-index"])
            assert start <= tick < end
            svg_starts.append((tick, part))
            if (tick, part) in tied_continuations:
                # A tied continuation stays in the score map but must not retrigger.
                assert tick not in track_starts[part]
            else:
                assert tick in track_starts[part]
    assert {t for t, _ in svg_starts} == {
        *(t for track in track_starts for t in track),
        *(t for t, _part in tied_continuations),
    }
    for previous, following in zip(page_ranges, page_ranges[1:]):
        assert previous[1] == following[0]
    # The user's m39 lower staff has two quarters in 3/8. Preserve it, and
    # delay BOTH parts of m41 to the shared boundary instead of drifting.
    boundary = round((40 * Fraction(3, 2) + Fraction(1, 2)) * midi.ticks_per_beat)
    assert boundary in track_starts[0] and boundary in track_starts[1]
    assert {(boundary, 0), (boundary, 1)} <= set(svg_starts)
    # Continuous batch reflow no longer requires a render-page break at a
    # source-page boundary; only playback continuity and note presence matter.


def _playback_sequence(text: str) -> list[int]:
    """One-based source measure numbers in performance order."""
    parts = parse_jianpu_parts(text)
    tracks = score_parts([part.score for part in parts])
    cells = [[measure] for score in tracks[0] for measure in score.measures]
    return [visit.source_index + 1 for visit in playback_visits(cells)]


def test_adjacent_repeat_groups_do_not_borrow_each_others_barline() -> None:
    # 第二组的 |: 与第一组的 :| 各在不同小节：不能把中间小节并进上一组。
    text = "1=C\n4/4\n|: 1 2 :| 3 |: 4 5 :| 6 |"
    assert _playback_sequence(text) == [1, 1, 2, 3, 3, 4]


def test_one_bar_repeat_group_plays_twice() -> None:
    text = "1=C\n4/4\n|: 1 :| 2 |"
    assert _playback_sequence(text) == [1, 1, 2]


def test_house_continues_across_a_page_break() -> None:
    # 页 1 末小节开 1 房子，页 2 开头再写一次 {1.}：解析层要折回同一栋。
    text = (
        '// @page 1\n// @part 1 name="P"\n1=C\n4/4\n|: 1 2 | {1.} 3 |\n'
        '// @page 2\n// @part 1 name="P"\n1=C\n4/4\n{1.} 4 5 :| {2.} 6 |'
    )
    parts = parse_jianpu_parts(text)
    assert parts[0].score.measures[-1].ending_start == "1"
    assert parts[0].score.measures[-1].ending_stop is None
    assert parts[1].score.measures[0].ending_start is None

    tracks = score_parts([part.score for part in parts])
    cells = [[measure] for score in tracks[0] for measure in score.measures]
    spans = ending_spans([cell[0] for cell in cells])
    assert [(span.number, span.start + 1, span.stop + 1) for span in spans] == [
        ("1", 2, 3),
        ("2", 4, 4),
    ]
    # 第 1 遍：1 2 3；第 2 遍：1（跳过 2-3）→ 2 房子 4。
    assert _playback_sequence(text) == [1, 2, 3, 1, 4]


def test_closed_house_at_page_end_still_closes() -> None:
    # 页末真有 :| 闭合时不能误判成续接。
    text = (
        '// @page 1\n// @part 1 name="P"\n1=C\n4/4\n|: 1 2 | {1.} 3 :|\n'
        '// @page 2\n// @part 1 name="P"\n1=C\n4/4\n{2.} 4 |'
    )
    parts = parse_jianpu_parts(text)
    assert parts[0].score.measures[-1].ending_stop == "1"
    assert parts[1].score.measures[0].ending_start == "2"
