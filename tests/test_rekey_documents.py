"""多分谱、多页与块内文本的调号重写和和弦块识别回归。"""

from __future__ import annotations

import pytest

from score_trans.domain.parse.jianpu_text import parse_jianpu_score
from score_trans.domain.parse.notation_types import JianpuSyntaxError
from score_trans.domain.transpose.rekey import rekey_text


@pytest.mark.parametrize(
    "block",
    ["/L: 春 风\n吹 来 /", "/C: w{C}\n/"],
)
def test_rekey_multipart_protects_blocks_without_hiding_following_parts(
    block: str,
) -> None:
    previous = (
        '// @part 1 name="A"\n1=C\n4/4\n1 2 3 4 |\n'
        f"{block}\n"
        '// @part 2 name="B"\n1=C\n4/4\n5 6 7 1 |'
    )
    current = previous.replace('// @part 2 name="B"\n1=C', '// @part 2 name="B"\n1=G')

    result = rekey_text(current, previous)

    assert result.skip_reason is None
    assert block in result.text
    assert result.text.endswith("1 2 3 4, |")
    parse_jianpu_score(result.text.split('// @part 2 name="B"')[0])


def test_rekey_multipage_chord_block_does_not_hide_next_page() -> None:
    previous = (
        '// @page 1 name="a.png"\n// @part 1 name="A"\n'
        "1=C\n4/4\n1 2 3 4 |\n/C: w{C}\n/\n"
        '// @page 2 name="b.png"\n// @part 1 name="A"\n'
        "1=C\n4/4\n5 6 7 1 |"
    )
    current = previous.replace(
        '// @part 1 name="A"\n1=C\n4/4\n5 6 7 1',
        '// @part 1 name="A"\n1=G\n4/4\n5 6 7 1',
    )

    result = rekey_text(current, previous)

    assert result.skip_reason is None
    assert "/C: w{C}\n/" in result.text
    assert result.text.endswith("1 2 3 4, |")


def test_rekey_multipart_allows_previous_part_without_final_barline() -> None:
    previous = (
        '// @part 1 name="A"\n1=C\n4/4\n1 2 3 4\n'
        '// @part 2 name="B"\n1=C\n4/4\n5 6 7 1 |'
    )
    current = previous.replace('// @part 2 name="B"\n1=C', '// @part 2 name="B"\n1=G')

    result = rekey_text(current, previous)

    assert result.skip_reason is None
    assert result.text.endswith("1 2 3 4, |")


@pytest.mark.parametrize(
    "text",
    [
        "1=C\n4/4\n1 2 3 4 |\n// 注释里提到 /C: 和弦",
        "title=我的/C:歌\n1=C\n4/4\n1 2 3 4 |",
        "1=C\n4/4\n1 2 3 4 |\n/L: 春 /C: 风 |\n/",
    ],
)
def test_chord_marker_inside_comments_titles_and_lyrics_is_plain_text(
    text: str,
) -> None:
    score = parse_jianpu_score(text)
    assert not [
        block for block in score.measures[0].text_blocks if block.role == "chord"
    ]


def test_inline_chord_marker_in_notation_is_still_rejected() -> None:
    with pytest.raises(JianpuSyntaxError):
        parse_jianpu_score("1=C\n4/4\n1 2 /C: {C} /")
