"""在真实谱和可选的本地曲谱库上校验完整 MusicXML → 简谱 → MIDI 往返。"""

from __future__ import annotations

import os
from collections import Counter
from fractions import Fraction
from pathlib import Path

import mido
import pytest
from score_trans.domain.parse.jianpu_text import parse_jianpu_scores
from score_trans.domain.parse.musicxml import musicxml_to_scores
from score_trans.domain.score.voices import preserve_voice_scores
from score_trans.domain.write.jianpu_text import scores_to_jianpu_document
from score_trans.models.score import JianpuScore
from score_trans.services.export.export_service import ExportService

_EXTRA = os.getenv("SCORE_TRANS_ROUNDTRIP_CORPUS", "")
_ROOT = Path(__file__).parent / "fixtures" / "musicxml"
_Edge = tuple[Fraction, int, bool]


def _samples() -> list[Path]:
    files = sorted(_ROOT.glob("*.musicxml"))
    if not files:
        raise ValueError("缺少内置 MusicXML 回归曲谱")
    for directory in filter(None, _EXTRA.split(os.pathsep)):
        extra = sorted(Path(directory).rglob("*.musicxml"))
        if not extra:
            raise ValueError(
                f"SCORE_TRANS_ROUNDTRIP_CORPUS 没有可测的 MusicXML 文件 {directory}"
            )
        files.extend(extra)
    return files


def _timeline(scores: list[JianpuScore], target: Path) -> Counter[_Edge]:
    ExportService().export_midi_scores(scores, target, require_playable_notes=True)
    midi = mido.MidiFile(target)
    edges: Counter[_Edge] = Counter()
    for track in midi.tracks:
        tick = 0
        for message in track:
            tick += message.time
            if message.type in ("note_on", "note_off"):
                on = message.type == "note_on" and message.velocity > 0
                edges[Fraction(tick, midi.ticks_per_beat), message.note, on] += 1
    return edges


def _assert_roundtrip(source: list[JianpuScore], tmp_path: Path) -> None:
    expected = _timeline(source, tmp_path / "source.mid")
    doc = scores_to_jianpu_document(
        source, polyphony_mode="preserve", source_tempos_only=True
    )
    (tmp_path / "output.jianpu").write_text(doc.text, encoding="utf8")
    result = parse_jianpu_scores(doc.text)
    actual = _timeline(result, tmp_path / "after.mid")
    assert actual == expected, (expected - actual, actual - expected)
    # 拆声线后还要比较各轨，避免不同乐器交换等时值音符而总谱对比仍通过。
    for index, (before, after) in enumerate(
        zip(preserve_voice_scores(source), result, strict=True)
    ):
        assert _lane(before) == _lane(after), f"声部 {index + 1} 的和弦、连音或起拍改变"


def _lane(score: JianpuScore) -> list[tuple]:
    return [
        (
            i,
            event.start or 0,
            event.duration,
            sorted((p.degree, p.octave, p.accidental) for p in event.pitches),
        )
        for i, measure in enumerate(score.measures)
        for event in measure.events
        if event.pitches
    ]


@pytest.mark.parametrize(
    "sample", _samples(), ids=lambda p: f"{p.parent.name}-{p.stem}"
)
def test_musicxml_corpus_roundtrip(sample: Path, tmp_path: Path) -> None:
    _assert_roundtrip(
        musicxml_to_scores(sample.read_text(encoding="utf-8-sig"), target_key="auto"),
        tmp_path,
    )


def test_full_rest_at_same_onset_does_not_delay_note(tmp_path: Path) -> None:
    xml = """<score-partwise><part-list><score-part id="P1"><part-name>Voice</part-name></score-part></part-list>
    <part id="P1"><measure number="1"><attributes><divisions>1</divisions></attributes>
    <note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>
    <backup><duration>4</duration></backup>
    <note><pitch><step>D</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice></note>
    </measure></part></score-partwise>"""
    _assert_roundtrip(musicxml_to_scores(xml), tmp_path)


def test_unpaired_tie_keeps_two_attacks(tmp_path: Path) -> None:
    from score_trans.domain.jianpu import jianpu_to_musicxml

    xml = jianpu_to_musicxml("1 1 2 3 |").replace(
        "</duration>", '</duration><tie type="start"/>', 1
    )
    scores = musicxml_to_scores(xml)
    assert scores[0].measures[0].events[0].tie_start
    _assert_roundtrip(scores, tmp_path)
    assert scores[0].measures[0].events[0].tie_start


def test_unpaired_wedge_warns_and_keeps_valid_pair(tmp_path: Path) -> None:
    from score_trans.domain.jianpu import jianpu_to_musicxml
    from score_trans.utils.warnings import collect_warnings

    xml = jianpu_to_musicxml(r"\< 1 2 \! 3 4 |").replace(
        "</measure>",
        '<direction><direction-type><wedge type="stop" number="3"/></direction-type></direction></measure>',
    )
    source = musicxml_to_scores(xml)
    with collect_warnings() as warnings:
        doc = scores_to_jianpu_document(source, polyphony_mode="preserve")
    assert any(w.key == "warning.unmatchedWedge" for w in warnings)
    assert len(parse_jianpu_scores(doc.text)[0].measures[0].ranges) == 1
    _assert_roundtrip(source, tmp_path)
