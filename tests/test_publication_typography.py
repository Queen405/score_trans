from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.models.render.layout import NoteTypographyRequest
from score_trans.services.render.engraving.fonts import (
    NOTE_FONT_WEIGHT,
    font_registry,
    note_font_profile,
    publication_text_font,
)
from score_trans.services.render.engraving.pitch_layout import pitch_layouts
from score_trans.services.render.engraving.style import PublicationStyle
from score_trans.services.render.main import (
    render_live_measure_preview,
    render_scores_a4_pages,
)
from score_trans.services.render.options import A4LayoutOptions


def test_publication_roles_use_real_weight_specific_outlines_and_metrics() -> None:
    score = parse_jianpu_score("title=茉莉花\n1=C\n4/4\n1 2 3 4 |")
    score.measures[0].events[0].lyric = "好"
    page = render_scores_a4_pages([score])[0]
    root = ET.fromstring(page.svg)
    expected = {
        "note": NOTE_FONT_WEIGHT,
        "lyric": 500,
        "score-title": 700,
        "score-key": PublicationStyle().score_label_weight,
        "score-tempo": PublicationStyle().score_label_weight,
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
        face = node.get("data-font-face", publication_text_font(class_name))
        glyphs, _ = font_registry().paths(text, weight, font=face)
        drawn_paths = [
            child.attrib["d"] for child in node if child.tag.endswith("path")
        ]
        assert drawn_paths == [glyph.path for glyph in glyphs]
        assert font_registry().measure(text, size, weight, font=face) > 0


@pytest.mark.parametrize(
    ("note_weight", "weight"), [(400, 500), (550, 600), (700, 700)]
)
def test_score_labels_follow_note_weight(note_weight: int, weight: int) -> None:
    score = parse_jianpu_score("title=标记\n1=C\n4/4\n1 2 3 4 | 1=G 3/4 5 6 7 |")
    changed = score.measures[1]
    changed.tempo = 88
    changed.repeat_count = 2
    pages = render_scores_a4_pages(
        [score], layout=A4LayoutOptions(note_font="arial", note_weight=note_weight)
    )
    root = ET.fromstring(pages[0].svg)
    roles = {
        "score-key",
        "score-meter-numerator",
        "score-meter-denominator",
        "score-tempo",
        "measure-attribute",
        "measure-no",
        "tempo-mark",
        "repeat-count",
    }
    nodes = [node for node in root.iter() if node.get("class") in roles]
    assert {node.get("class") for node in nodes} == roles
    for node in nodes:
        assert int(node.attrib["data-font-weight"]) == weight
        face = node.get("data-font-face", publication_text_font(node.attrib["class"]))
        glyphs, _ = font_registry().paths(node.attrib["aria-label"], weight, font=face)
        assert [path.attrib["d"] for path in node if path.tag.endswith("path")] == [
            glyph.path for glyph in glyphs
        ]


def test_note_layout_bounds_match_the_bundled_sans_outline() -> None:
    score = parse_jianpu_score("1=C\n4/4\n1 2 3 4 |")
    event = score.measures[0].events[0]
    page = render_scores_a4_pages([score])[0]
    root = ET.fromstring(page.svg)
    note = next(item for item in root.iter() if item.attrib.get("class") == "note")
    assert int(note.attrib["data-font-weight"]) == NOTE_FONT_WEIGHT
    assert font_registry().paths(
        "1", NOTE_FONT_WEIGHT, font="sans"
    ) != font_registry().paths("1", NOTE_FONT_WEIGHT)

    style = PublicationStyle()
    scale = float(note.attrib["data-font-size"]) / style.note_size
    _, _, width, height = map(float, note.attrib["data-bbox"].split())
    box = pitch_layouts(event, style)[0].note_box
    assert width == pytest.approx(box.width * scale, abs=0.001)
    assert height == pytest.approx(box.height * scale, abs=0.001)


@pytest.mark.parametrize("choice", ["arial", "arimo", "noto-serif"])
@pytest.mark.parametrize("note_weight", [400, 475, 550, 700])
def test_selected_note_font_matches_drawn_outline_and_layout(
    choice: str, note_weight: int
) -> None:
    score = parse_jianpu_score("title=Typography\n1=C\n4/4\n1 2 3 4 |")
    layout = A4LayoutOptions(note_font=choice, note_weight=note_weight)
    page = render_scores_a4_pages([score], layout=layout)[0]
    note = next(
        node for node in ET.fromstring(page.svg).iter() if node.get("class") == "note"
    )
    face, weight, width_scale = note_font_profile(choice, note_weight)
    assert note.attrib["data-font-face"] == face
    assert note.attrib["data-font-weight"] == str(weight)
    assert float(note.get("data-scale-x", "1")) == width_scale
    (glyph,) = font_registry().paths("1", weight, font=face)[0]
    path = next(child for child in note if child.tag.endswith("path"))
    assert path.attrib["d"] == glyph.path
    style = PublicationStyle(
        note_font_face=face, note_font_weight=weight, note_width_scale=width_scale
    )
    layout_box = pitch_layouts(score.measures[0].events[0], style)[0].note_box
    _, _, width, height = map(float, note.attrib["data-bbox"].split())
    assert width == pytest.approx(layout_box.width * layout.content_scale, abs=0.001)
    assert height == pytest.approx(layout_box.height * layout.content_scale, abs=0.001)
    font_key = f":font-{choice}" if choice != "arimo" else ""
    if weight == 700 and choice != "noto-serif":
        weight_key = ""
    elif weight == 400:
        weight_key = ":note-regular"
    else:
        weight_key = f":note-weight-{weight}"
    if font_key or weight_key:
        assert page.layout_key.endswith(font_key + weight_key)
    assert weight == note_weight
    if choice == "arial" and 400 < weight < 700:
        assert face == "sans"
        assert font_registry().paths("1", weight, font=face) != font_registry().paths(
            "1", 400, font=face
        )


def test_arial_option_falls_back_to_full_width_arimo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from score_trans.services.render.engraving import fonts

    font_registry.cache_clear()
    monkeypatch.setattr(fonts, "_load_system_arial", lambda **_: None)
    try:
        assert fonts.note_font_profile("arial") == ("sans", 700, 1.0)
        assert fonts.note_font_profile("arial", 400) == ("sans", 400, 1.0)
    finally:
        font_registry.cache_clear()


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


def test_note_typography_uses_only_numeric_weight_for_all_fonts() -> None:
    assert set(NoteTypographyRequest.model_fields) == {
        "jianpu_note_font",
        "jianpu_note_weight",
    }
    for font in ("arial", "arimo", "noto-serif"):
        assert NoteTypographyRequest(jianpu_note_font=font).jianpu_note_weight == 700
        assert (
            NoteTypographyRequest(
                jianpu_note_font=font, jianpu_note_weight=520
            ).jianpu_note_weight
            == 520
        )
