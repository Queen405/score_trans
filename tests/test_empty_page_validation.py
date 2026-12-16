from __future__ import annotations

import pytest
from score_trans.domain.jianpu import jianpu_to_musicxml
from score_trans.domain.parse.validation.diagnostics import validate_jianpu_document
from score_trans.domain.parse.jianpu_text import parse_jianpu_parts
from score_trans.domain.parse.notation_types import JianpuSyntaxError


@pytest.mark.parametrize("config", ["tempo=oops", "3/0", "key=C", "time=4/4"])
def test_trailing_config_is_validated_at_source(config: str) -> None:
    text = f'// @page 1\n// @part 1 name="🎵"\nw1 |\n// @page 2\n{config}'
    with pytest.raises(JianpuSyntaxError) as caught:
        jianpu_to_musicxml(text)
    assert caught.value.token.line == 5
    assert validate_jianpu_document(text)[0]
    assert len(parse_jianpu_parts(text, recover=True)) == 1
