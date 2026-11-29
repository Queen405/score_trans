from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.services.render.engraving.fonts import (
    NOTE_FONT_WEIGHT,
    NOTE_LAYOUT_WEIGHT,
    font_registry,
)
from score_trans.services.render.main import (
    render_live_measure_preview,
    render_scores_a4_pages,
)


def test_publication_roles_use_real_weight_specific_outlines_and_metrics() -> None:
    score = parse_jianpu_score("title=茉莉花\n1=C\n4/4\n1 2 3 4 |")
    score.measures[0].events[0].lyric = "好"
    page = render_scores_a4_pages([score])[0]
    root = ET.fromstring(page.svg)
    expected = {
        "note": NOTE_FONT_WEIGHT,
        "lyric": 500,
        "score-title": 700,
        "score-meta": 500,
    }
    for class_name, weight in expected.items():
        node = next(
            item
            for item in root.iter()
            if class_name in item.attrib.get("class", "").split()
        )
        assert int(node.attrib["data-font-weight"]) == weight
        text = node.attrib["aria-label"]
        size = float(node.attrib["data-font-size"])
        assert font_registry().paths(text, weight)[0]
        assert font_registry().measure(text, size, weight) > 0
    assert font_registry().paths("1", 500) != font_registry().paths("1", 700)


def test_note_optical_weight_does_not_replace_stable_layout_metrics() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    page = render_scores_a4_pages([score])[0]
    root = ET.fromstring(page.svg)
    note = next(item for item in root.iter() if item.attrib.get("class") == "note")
    weight = int(note.attrib["data-font-weight"])
    assert weight == NOTE_FONT_WEIGHT
    assert NOTE_LAYOUT_WEIGHT == 500
    size = float(note.attrib["data-font-size"])
    assert font_registry().measure("1", size, weight) > font_registry().measure(
        "1", size, 700
    )


def test_live_and_a4_render_share_cold_fonts_safely() -> None:
    text = "title=简谱并发字体验证\n1=C\n4/4\n1 2 3 4 | 5 6 7 1' |"
    font_registry.cache_clear()
    font_registry()
    workers = 8
    ready = Barrier(workers)
    previous_interval = sys.getswitchinterval()

    def render(index: int) -> str:
        ready.wait(timeout=10)
        if index % 2:
            return render_live_measure_preview(text, len(text)).svg
        return render_scores_a4_pages([parse_jianpu_score(text)])[0].svg

    # Exercise overlapping lazy table loads in the same registry.
    try:
        sys.setswitchinterval(0.00002)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            assert all(
                svg.startswith("<svg") for svg in pool.map(render, range(workers))
            )
    finally:
        sys.setswitchinterval(previous_interval)
        font_registry.cache_clear()
