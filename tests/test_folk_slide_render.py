"""民乐滑音和板前花的方向、笔画及与数字的位置关系。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import pytest

from score_trans.domain.jianpu import parse_jianpu_score
from score_trans.services.render.main import render_jianpu_svg, render_score_svg


def _score(profile: str, body: str) -> ET.Element:
    return ET.fromstring(render_jianpu_svg(f"instrument={profile}\n4/4\n{body} |"))


def _glyph(root: ET.Element, name: str) -> ET.Element:
    return next(n for n in root.iter() if name in n.get("class", "").split())


def _box(node: ET.Element) -> list[float]:
    return list(map(float, node.attrib["data-bbox"].split()))


@pytest.mark.parametrize("token", ["sh", "xh", "ds", "dx"])
def test_erhu_straight_arrow(token: str) -> None:
    root = _score("erhu", f"^{token} 3")
    mark = _glyph(root, "performance-mark")
    x, y, w, h = _box(mark)
    nx, ny, nw, nh = _box(_glyph(root, "note"))
    assert (x + w < nx) if token in ("sh", "xh") else (x > nx + nw)
    assert y + h / 2 == pytest.approx(ny + nh / 2, abs=2)
    path = _glyph(mark, "performance-mark-primitive").attrib["d"]
    assert path.count("L") == 3 and "Q" not in path
    x1, y1, x2, y2, *_ = map(float, re.findall(r"-?[\d.]+", path))
    assert x2 - x1 == pytest.approx(abs(y2 - y1))
    assert (y1 > y2) == (token in ("sh", "ds"))


@pytest.mark.parametrize("token", ["sh", "xh", "bq"])
def test_zheng_shoulder(token: str) -> None:
    root = _score("guzheng", f"^{token} 3")
    x, y, w, h = _box(_glyph(root, "performance-mark"))
    nx, ny, nw, nh = _box(_glyph(root, "note"))
    assert (x > nx + nw) if token == "sh" else x + w < nx
    assert y + h / 2 < ny + nh / 4


@pytest.mark.parametrize("body,left", [("3 ^lh 5", False), ("5 ^lh 3", True)])
def test_zheng_slide_arrow_endpoint(body: str, left: bool) -> None:
    path = _glyph(_score("guzheng", body), "slide").attrib["d"]
    x, y, cx, cy, end, ey, _, _, tip, *_ = map(float, re.findall(r"-?[\d.]+", path))
    assert cy < min(y, ey)
    assert tip == pytest.approx(min(x, end) if left else max(x, end))


def test_guzheng_sweep_follows_notes_until_rest_or_next_group() -> None:
    root = _score("guzheng", "^sy s1 s1 s1 s1 s2 ^sy s3 s0 s4")
    paths = [
        _glyph(n, "performance-mark-primitive").attrib["d"]
        for n in root.iter()
        if n.get("data-mark") == "guzheng-sweep-tremolo"
        and "performance-mark" in n.get("class", "").split()
    ]
    assert len(paths) == 5
    assert paths[0] == paths[4] and paths[0].count("Q") == 2
    assert paths[1] == paths[3] != paths[2]


def test_on_beat_flower_is_centered_on_digit() -> None:
    root = _score("guzheng", "^zb q3 q5")
    _, y, _, h = _box(_glyph(root, "performance-mark"))
    _, ny, _, nh = _box(_glyph(root, "note"))
    assert y + h / 2 == pytest.approx(ny + nh / 2, abs=1)


@pytest.mark.parametrize("profile", ["erhu", "ruan", "guzheng"])
def test_harmonic_dot_only_for_guzheng(profile: str) -> None:
    mark = _glyph(_score(profile, "^zr 5"), "performance-mark")
    circles = [n for n in mark.iter() if n.tag.endswith("circle")]
    assert len(circles) == (2 if profile == "guzheng" else 1)
    assert circles[0].get("fill") == "none"
    if profile == "guzheng":
        assert circles[1].get("fill") != "none"


@pytest.mark.parametrize("part", ["voice", "staff"])
def test_sweep_stays_in_its_voice_and_preserves_source(part: str) -> None:
    score = parse_jianpu_score("""instrument=guzheng
4/4
^sy 1 2 3 4 |""")
    events = score.measures[0].events
    events[0].source_roles["technical"] = ["sweep-origin"]
    for index, event in enumerate(events):
        setattr(event, part, str(index % 2 + 1))
    root = ET.fromstring(render_score_svg(score))
    marks = [n for n in root.iter() if n.get("aria-label") == "guzheng-sweep-tremolo"]
    assert len(marks) == 2
    assert all(n.get("data-source-ids") == "sweep-origin" for n in marks)
    assert all(not event.technical for event in events[1:])
