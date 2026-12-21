from __future__ import annotations

import pytest
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.notation_types import JianpuSyntaxError


def test_empty_part_still_checks_group_syntax() -> None:
    text = '// @part 1 name="A" group=bad\n// @part 2 name="B"\nw1 |'
    with pytest.raises(JianpuSyntaxError) as caught:
        jianpu_to_musicxml(text)
    assert caught.value.token.value == "bad"
    assert (
        validate_jianpu_document(text)[0][0].description.key == "diagnostic.groupNumber"
    )
    assert [p.part_name for p in parse_jianpu_parts(text, recover=True)] == ["B"]
