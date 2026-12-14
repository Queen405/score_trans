from __future__ import annotations

from score_trans.domain.jianpu import (
    jianpu_to_musicxml,
    normalize_jianpu_text,
    parse_jianpu_scores,
)


def test_unmarked_music_stays_on_its_source_page() -> None:
    text = (
        '// @page 1 name="front🎵.png"\n1=G\n'
        '// @page 2 name="a.png"\nw1 |\n'
        '// @page 3 name="b.png"\nw2 |\n'
        '// @page 4 name="back.png"'
    )
    normalized = normalize_jianpu_text(text)
    scores = parse_jianpu_scores(normalized)
    assert [s.page_index for s in scores] == [1, 2]
    assert [s.source_key for s in scores] == ["G", "G"]
    assert [s.measures[0].events[0].pitches[0].degree for s in scores] == [1, 2]
    assert [
        line for line in normalized.splitlines() if line.startswith("// @page")
    ] == [line for line in text.splitlines() if line.startswith("// @page")]
    assert jianpu_to_musicxml(text).count("<part id=") == 1
    assert normalize_jianpu_text(normalized) == normalized
